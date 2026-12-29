"""One phone call, turn by turn.

The model listens: it turns the other person's words into facts. Code checks those
facts against the words, picks the next move, and says a fixed line.
"""
import asyncio
import json
import re
from dataclasses import asdict, dataclass, field, replace

from . import trust
from .board import Board, Quote
from .charges import BY_USE, OWN_METER, PARTS, PER, SAME, THE_DEPOSIT, WAITS, Charge, Total, _key, all_clear, as_text, beside_it, by_name, by_the_meter, estimates, heard_charges, in_unit, is_electricity, merged, meter_of, metered, own_meters, same_charge, shown_total, spoken, total
from . import asked_back, changed, group
from .haggle import MOVES, OFFERS, PAID_APART, STYLES, first_offer, first_share, is_everyday, next_offer, part_of, rounded, sweetener, usual_for
from .lines import IS_IT_ALL, IS_IT_WITH, WITH_ALL, ASKS_RECORDED, ASKS_WHO, CAN_YOU, CHARGE_PER, FOR_WHOM, HOW_MUCH, IDENTITY, LANGUAGES, LINES, SOMEONE, covers_text, detail_text, in_area, in_parts, line, not_total, price_text, telugu_visit, together, unsafe
from .own import OWN, to_mention
from .private import sentences
from .sounds import not_ours
from .spoken import aloud, in_digits, in_full
from .switch import WORD_END, WORD_START, Switch, in_english_letters, language_of, right_language, whole
from .tongues import TONGUES
from .money import has_spelled_amount, is_price_of, is_range, is_time_amount, non_rent_numbers, not_a_month_numbers, number_mentions, numbers, percents, rupees, said, tells_money

FIRM_ENOUGH = 0.7
MAX_ASKS = 2
MAX_UNCLEAR = 3       # times in a row we ask again when both were talking
DEPOSIT = re.compile(r"\b(?:deposit|advance|token)\b|डिपॉ(?:ज|ज़)िट|डिपोजिट|एडवांस|टोकन|డిపాజిట్|అడ్వాన్స్|టోకెన్", re.I)
HAGGLE = (*MOVES, "confirm")
RIVALS = ("rival", "why_not", "own_quote", "own_why_not", "own_price", "own_old")
NO_AI = "did not want to talk to an AI"


@dataclass
class Item:
    """Something the price has to cover, or we cannot compare it: food for a PG, the visit charge for a repair."""
    id: str
    label: str                                      # English, for the page
    say: dict                                       # the noun in each language
    words: list[str] = field(default_factory=list)  # other ways people say it


@dataclass
class Question:
    """One extra question. The user has seen the exact wording before any call."""
    label: str
    kind: str       # text / yes_no / amount
    ask: dict       # the whole question in each language
    less: dict = field(default_factory=dict)        # how to ask for less of it, if the price will not move: a smaller deposit


@dataclass
class Brief:
    """What the user told us, once."""
    want: str
    area: str
    budget: int | None = None                       # the price to aim for. A place may be told this
    per: str = "job"                                # month / day / visit / piece / job
    kind: str = "service"                           # service: "can you do that?"  thing: "do you have that?"
    about: str = ""                                 # only what the user agreed to share
    must_include: list[Item] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    want_in: dict = field(default_factory=dict)     # the same in each language
    area_in: dict = field(default_factory=dict)
    ask_price: bool = True
    bargain: bool = True
    place_type: str = "place"
    limit: int | None = None                        # the most they would pay. Taken out before any call: see Call
    who: str = ""                                   # first name, if the user gave one
    first_ask: dict = field(default_factory=dict)   # "is any bed free?", if there is a better question than the usual one
    when: str = ""                                  # "from 5 January", "today after 4 pm"
    when_in: dict = field(default_factory=dict)     # the same in each language, said after the thing
    own_quote: dict | None = None                   # a price the user already has, as they confirmed it: amount, what, covers, from, date. See own.py
    count: int | None = None                        # for so many people or jobs, if the user gave a number. Every price is then for one. See group.py
    reason: dict = field(default_factory=dict)      # why a place should want this customer, from the request: a full sentence
    find_out: bool = False                         # set only by a ready-made FindOut

    @property
    def shared(self) -> str:
        """Everything a place may be told about the user, in English."""
        return f"{self.about} {self.reason.get('en-IN', '')}".strip()

    @property
    def need(self) -> str:
        """What is wanted and when, in English."""
        many = group.how_many("en-IN", self)
        want = f"{self.want}, {many}" if many else self.want
        return want if not self.when or self.when.lower() in self.want.lower() else f"{want}, {self.when}"

    @property
    def told(self) -> str:
        """What the caller itself may answer from when a place asks something."""
        who = f"It is for {self.who}." if self.who else "It is for a customer, who has not given a name to share."
        return f"They need {self.need}. {who} {self.shared}".strip()

    @property
    def for_today(self) -> bool:
        return re.search(r"\b(?:today|tonight|now)\b", self.need, re.I) is not None


@dataclass
class Place:
    id: str
    name: str
    lang: str
    phone: str = ""


@dataclass
class Cover:
    """Is one must-have item inside the price?"""
    state: str | None = None       # included / extra / none (they do not offer it) / None: not known yet
    cost: int | None = None        # rupees, if extra
    percent: float | None = None   # "18% GST", if extra


@dataclass
class Facts:
    available: bool | None = None
    instead: str | None = None      # what they offered when they cannot do it as asked: "tomorrow morning"
    price: int | None = None
    covers: dict[str, Cover] = field(default_factory=dict)
    charges: list[Charge] | None = None   # what else would have to be paid. None: not asked or not said yet
    other_charges: str | None = None      # the same in words, "none" if there is nothing
    answers: dict[str, str] = field(default_factory=dict)
    usual: dict[str, str | None] = field(default_factory=dict)      # what the price usually covers in this trade: included / extra / none, or None: not mentioned
    moments: dict[str, dict] = field(default_factory=dict)          # when they last said each thing: its value, the number of the line, and the round of calls once that is over
    changed: list[dict] = field(default_factory=list)               # what they said one way first and another way later. See changed.py
    whole: int | None = None              # for several people or jobs: what they said for all of them, when the price is worked out from that
    whose: bool = False                   # is their price for one, or for all of them? Not clear yet
    muddled: bool = False                 # an amount they said does not fit what we noted: no total until they say it all together
    folded: list[str] = field(default_factory=list)                 # their price is for everything, also for these, and we do not know how much of it that is
    meter: bool | None = None             # electricity goes by the meter (True), or is a fixed amount (False). None: they have not said
    own_meter: list[str] = field(default_factory=list)              # water or gas, when they said it goes by a meter too
    raised_from: int | None = None        # what everything came to before they put it up in the same call

    def note_charges(self, charges: list[Charge] | None, per: str) -> None:
        if charges and (self.meter or self.own_meter):
            charges = [metered(c, self.meter, self.own_meter) for c in charges]
        self.charges, self.other_charges = charges, as_text(charges, per)


@dataclass
class Say:
    text: str
    move: str
    done: bool = False
    rival: Quote | None = None
    english: str | None = None      # the same line in English, for the page
    aloud: str = ""                 # the line as it is spoken, with the amounts in words

    @property
    def caption(self) -> str:
        return self.aloud if self.english else _heading(self.text)


def _null(kind, **more):
    return {"anyOf": [{"type": kind, **more}, {"type": "null"}]}


def heard_schema(brief: Brief) -> dict:
    """The form the model fills in after each turn. Items and questions depend on the task."""
    form = {"main_job": _null("string", enum=["yes", "no"]), "available": _null("string", enum=["yes", "no"]), "instead": _null("string"),
            "price": _null("integer"), "total": _null("integer")}
    for i, _ in enumerate(brief.must_include, 1):
        form[f"item_{i}"] = _null("string", enum=["included", "extra", "none"])
        form[f"item_{i}_cost"] = _null("integer")
    for i, _ in enumerate(usual_for(brief), 1):
        form[f"usual_{i}"] = _null("string", enum=["included", "extra", "none"])
    form["other_charges"] = _null("array", items={"type": "object", "properties": {"name": {"type": "string"}, "amount": _null("integer"), "per": {"type": "string", "enum": list(PER)}},
                                                  "required": ["name", "amount", "per"], "additionalProperties": False})
    for i, _ in enumerate(brief.questions, 1):
        form[f"answer_{i}"] = _null("string")
    form |= {k: {"type": "boolean"} for k in ("agreed_to_our_amount", "wants_no_calls", "asks_who_is_calling", "asks_about_recording", "refuses_ai", "wants_booking_or_advance", "asked_us_something")}
    form |= {"our_answer": _null("string"), "our_answer_in_english": _null("string"), "english": _null("string")}
    return {"type": "object", "properties": form, "required": list(form), "additionalProperties": False}


LISTEN = """You take notes while an assistant phones a {place_type} in India for someone who needs: {want}.
Read their LATEST words and record only what they say in them. Use null for anything they did not say just now. Never guess.
All amounts are plain integers in rupees: "साढ़े सात हज़ार" is 7500, "7.5 thousand" is 7500.
- main_job: do they do this kind of work, or have this kind of thing, at all{without}? "yes", "no", or null if they did not make it clear. "We can come, but we don't do gas refills" is "yes". "We don't repair ACs or refill gas" is "no".
- available: "yes" if they have it or can do it as asked, "no" if not. If it is needed today and they can only do it another day, that is "no". If they can do it but not one part of it, or leave out something listed below, that is "yes" and that item is "none".
- instead: only if available is "no" and they offer something else, such as another day: what, in a few English words, like "tomorrow morning".
- price: their price for the job or thing{per}, without items they charge separately. If they now give a lower price, record the new one. If they say they will reduce by some amount, subtract it from the known price. An inspection, checking or visiting fee is not the price. If they say the price is only known after inspection, use null.
- total: only if they give one number and say it is for everything together.
{items}- other_charges: a list of everything else that would have to be paid and is not covered above, one entry for each. [] if they say there is nothing else. Never put these amounts in price.
  name: what it is for, in 1 to 3 English words. For a charge that is already known, use exactly the same name. amount: rupees in digits, exactly as they said it, or null if they gave no amount or it depends on something. 0 if they say they will drop that charge, or agree when asked to leave it out. A count, a floor or a distance is not an amount.
  per: {charge_per} "month", "day", "visit" or "piece" if it is for each of those. "percent" if it is a rate, such as 18% GST: then amount is the rate. "unclear" if they did not make clear what it is for, or it is for something else, such as each kilometre.
{questions}- agreed_to_our_amount: true only if the assistant's last line named an amount and they clearly accept that amount. "We'll see" is false.
- wants_no_calls: true if they want the call to stop or are angry about being called. Being too busy to talk counts, but not if they still answer and only mention that they have other calls.
- asks_who_is_calling: true only if they ask in these words who or what is on the phone with them: a name, a person, a company, a machine, a real human. Also if they ask other things too. False if they ask about the thing or the job, such as which company the AC is from, or only repeat that it is an AI.
- asks_about_recording: true only if they ask in these words whether this call is recorded, or whether we record calls.
- refuses_ai: true if they will not talk to an AI or a machine: they ask for a human instead, or say the customer should call them directly.
- wants_booking_or_advance: true if they ask for an advance, a payment or a booking now.
- asked_us_something: true if they ask the assistant any other question, for example who it is for, or for an address. False if they only invite more questions, such as "what else?", "tell me", "anything else?" or "do you want to ask anything more?", or make a joke.
- our_answer: if asked_us_something, the answer in {language} in one polite sentence of at most 8 words, using ONLY the facts in "the user". Give only the one fact they asked for, such as the day when they ask when, only what is wrong with the thing when they ask what the problem is ("it runs but does not cool"), or what the user does when they ask that. Add nothing else about the job. Leave the person out, the way people do on the phone: "from 5 January", "only one person", "a student". No name, no "they", and never "I" or "we". Do not read out field names. Write numbers and dates in digits. null if that does not contain the answer. Never mention prices, other places, booking or promises.
- our_answer_in_english: exactly what our_answer says, in English.
- english: a full, exact English translation of their latest words, with amounts in digits. Always fill this in, unless they spoke only English."""


def listen_prompt(brief: Brief, lang: str) -> str:
    items = "".join(f'- item_{i}: about "{x.label}": "included" if the price already covers it or there is no charge for it, "extra" if it costs more on top, "none" if they do not offer it at all. '
                    f'item_{i}_cost: what they charge for it separately, in rupees. Never a percentage.\n' for i, x in enumerate(brief.must_include, 1))
    items += "".join(f'- usual_{i}: about "{x.label}": "included", "extra" or "none" in the same way, only if they say so. An amount for it goes in other_charges.\n' for i, x in enumerate(usual_for(brief), 1))
    kinds = {
        "yes_no": "yes or no, plus only any exact time, number, or condition the owner actually said in this reply (never invent one)",
        "amount": "the amount in digits, or the duration they said, plus only any condition the owner actually said in this reply (\"only\" after an amount means nothing else, not a condition)",
        "text": "in as few English words as possible, copying only facts, times, numbers, and conditions the owner actually said in this reply (never invent one)",
    }
    if brief.find_out:
        kinds = dict.fromkeys(kinds, "copy their exact words from this reply, including units and conditions. Include corrections to earlier answers. Never infer or convert a fee")
    questions = "".join(f'- answer_{i}: their answer to "{q.ask["en-IN"]}", if they gave it: {kinds[q.kind]}.\n' for i, q in enumerate(brief.questions, 1))
    return (LISTEN.replace("{without}", f", leaving aside {together('en-IN', [x.label for x in brief.must_include])}" if brief.must_include else "").replace("{place_type}", brief.place_type).replace("{want}", brief.need)
            .replace("{per}", {"month": " per month", "day": " per day", "visit": " per visit", "piece": " for one"}.get(brief.per, "") + (" for one of them" if brief.count and brief.per != "piece" else ""))
            .replace("{items}", items).replace("{questions}", questions).replace("{language}", LANGUAGES[lang])
            .replace("{charge_per}", '"once" if it is paid one time.' if brief.per != "job" else '"once" for a one-time charge, which is usual for a job like this.'))


# The small words she begins with. The same one twice in a row sounds like a machine
STARTS = re.compile(rf"\W*(चलो|ठीक है|अच्छा|मतलब|तो|हाँ|नहीं|और|సరే|అయితే|అంటే|మరి|ఆ(?=,)|లేదండి|okay|alright|fine|so|yes|no){WORD_END}", re.I)
# Words that make a late "no" really mean "not available", even when we did not just ask.
NOT_ALL_KNOWN = "Full total not known"          # a firm price, with something beside it that has no amount
AS_SAID = re.compile(r"\bas (?:i|we) (?:said|told)\b|\b(?:same|as) (?:as )?(?:before|earlier)\b|जैसा (?:बोला|बताया|कहा)|(?:बोला|बताया) था|చెప్పినట్టు|చెప్పాను కదా", re.I)
INCLUDED = re.compile(r"\bincluded?\b|\binclusive\b|\bin (?:it|this|that)\b|इसी में|उसी में|शामिल|ఇందులో|అందులో", re.I)
GONE = re.compile(r"\bfull\b|no room|sold out|out of stock|finished|\bclosed\b|not available|फुल|भर ग|खाली नहीं|ख़त्म|खत्म|ఫుల్|నిండ|ఖాళీ లే|ఖాళీగా లే|అయిపో", re.I)
CANNOT = re.compile(r"\b(?:can't|cannot|can not|won't|unable)\b|नहीं (?:हो पा|कर पा|आ पा|हो सक|कर सक|आ सक)|కుదరదు|చేయలే|రాలే", re.I)
NOT_TODAY = re.compile(r"\bnot (?:possible )?(?:today|now)\b|आज (?:तो )?(?:नहीं|मुश्किल)|(?:ఈరోజు|ఈ రోజు|ఇవాళ) (?:కాదు|కుదరదు|లేదు)", re.I)
CANNOT_COME = re.compile(r"\b(?:can't|cannot|can not|won't|not able to|unable to) (?:come|send|make it|visit)\b|no ?one (?:can|to) (?:come|send)|नहीं (?:आ|भेज) (?:पा|सक)|రాలే|పంపలే", re.I)
TAKES_BACK = re.compile(r"no longer|not valid|any ?more|\bmistake\b|forget (?:that|the) price|अब नहीं|गलती|ग़लती|పొరపాటు|ఇప్పుడు లేదు", re.I)
COUNTER_OFFER = re.compile(r"\b(?:i|we)(?: can| will|'ll) (?:do|give|offer|make|take|go to)\b|\b(?:take it for|give it for|my price is)\b|कर देता|दे देता|दे दो|ले लो|दे सकता|ఇస్తా|చేస్తా", re.I)
CONDITIONAL = re.compile(r"\b(?:if|unless|subject to|come (?:and )?(?:see|look|check)|after (?:a |the )?(?:visit|look))\b|आकर देख|आ के देख|पहले देख|अगर|అయితే", re.I)
REJECTS_PRICE = re.compile(r"\b(?:can't|cannot|won't|can't possibly|will not) (?:do|give|offer|take|accept|make it) (?:that|it|this|(?:for )?₹?\d)|\b(?:take it back|withdraw (?:that|the) offer)\b", re.I)
BASE_ONLY = re.compile(r"\brent\b|\broom\b|\bservice\b|\brepair\b|\bonly the\b|किराय|रूम|कमर|सर्विस|रिपेयर|అద్దె|రూమ్|సర్వీస్|రిపేర్", re.I)
OTHER_DAY = re.compile(rf"\btomorrow\b|day after|next week|\bkal\b|{whole('कल')}|परसों|रविवार|सोमवार|రేపు|ఎల్లుండి", re.I)
TODAY = re.compile(r"\btoday\b|\btonight\b|\baaj\b|आज|ఈరోజు|ఈ రోజు|ఇవాళ|ఇవ్వాళ", re.I)
AFTER_LOOKING = trust.AFTER_LOOKING
SAYS_YES = re.compile(whole(r"yes|yeah|yep|correct|right|of course|included|हाँ|हां|जी|बिल्कुल|बिलकुल|हाँजी|అవును|అవునండి|ఆ|హా|ఉంటుంది|ఉన్నాయి|కలిపే"), re.I)
NO_PROBLEM = re.compile(r"\bno problem\b|कोई बात नहीं|कोई दिक्कत नहीं|పర్వాలేదు", re.I)
BUSY = re.compile(r"\bbusy\b|(?:other|many|more) calls\b|calls? (?:ఉన్నాయి|వస్తున్నాయి|आ रहे|आ रही)|త్వరగా|(?:टाइम|time|समय) नहीं|जल्दी (?:बोल|बता|कर)|बिज़ी|बिजी|బిజీ", re.I)
INDIC = re.compile(r"[\u0900-\u0D7F]")
NO_ANSWER = ("none", "null", "n/a", "na", "unknown", "not mentioned", "not said", "not specified")
STOP = re.compile(r"(?:don't|do not|stop|never) call|(?<!will )(?<!'ll )hang up|(?:call|phone|फ़ोन|फोन|कॉल) (?:मत|बंद|रख)|(?:call|phone|ఫోన్|కాల్) (?:చేయ(?:కండి|వద్దు)|పెట్టే)", re.I)
CLEAR_NO = re.compile(whole(r"no|nope|stop|nahi+n?|नहीं|नही|मत|बस|బస్|లేదు|వద్దు|చాలు|ఆపండి"), re.I)
NOTHING_ELSE = re.compile(r"\b(?:nothing (?:else|extra|more)|no (?:other|extra|more|additional) (?:charge|cost|fee)|that's all)|और कुछ नहीं|कुछ और नहीं|(?:कोई|कुछ) (?:(?:और|एक्स्ट्रा|extra|अलग) )?(?:(?:चार्ज|charge) )?नहीं|बस इतना|सब (?:कुछ )?(?:इसी में|included|मिला)|ఇంకేమీ (?:ఛార్జీ\S* |చార్జీ\S* |charges? )?లే|(?:వేరే|ఇంకా|ఇంక) (?:ఎటువంటి |ఏ )?(?:ఛార్జీ|చార్జీ|charge)\S* (?:ఏమీ |ఏవీ )?(?:లే|ఉండవ)|ఇంకేం లే|(?:charges?|ఛార్జీ\S*|చార్జీ\S*) (?:ఏమీ |ఏవీ |అస్సలు )?(?:లేవు|ఉండవు)|(?:ఏమీ|అస్సలు) (?:లేవు|ఉండవు|ఉండదు)|వేరే ఛార్జీ\w* (?:ఏమీ )?లే|(?:వేరే|ఇంకా|ఇంక) (?:ఏమీ|ఏం|ఏవీ) లే", re.I)
# The same after a question about something else: "nothing" alone may be the answer to that
NO_OTHER = re.compile(r"\bnothing (?:else|extra|more)|\bno (?:other|extra|more|additional) (?:charge|cost|fee)|और कुछ नहीं|कुछ और नहीं|(?:charge|चार्ज)\w* नहीं|ఇంకేమీ (?:charges? |ఛార్జీ\S* |చార్జీ\S* )?లే|(?:charges?|ఛార్జీ\S*|చార్జీ\S*) (?:ఏమీ |ఏవీ )?(?:లేవు|ఉండవు)", re.I)
# Without one of these, talk about the food ("where will you get food like this?") does not mean it is no longer in the price.
NOT_IN_IT = re.compile(r"\b(?:without|extra|separate|separately|not includ\w*|no longer|excluding|only)\b|\bno (?:food|meals?)\b|बिना|(?:शामिल|included) नहीं|छोड़|अलग|सिर्फ़|सिर्फ|ऊपर से|లేకుండా|కాకుండా|విడి|మాత్రమే", re.I)
SELF = re.compile(rf"\b(?:we|us|our|I|I'm|me|my)\b|{whole('हम|हमें|हमारे?|मैं|मुझे|मेर[ाेी]')}|{whole('మేము|మేం|మనం|నేను|నాకు|మాకు|నా')}", re.I)
# They have said this is as far as they go: cheering or thanking them for "a start" would sound deaf.
LAST_WORD = re.compile(r"\b(?:last|lowest|final|fixed|impossible|(?:can't|cannot|can not|won't|will not|not possible to|unable to|never)\b.{0,30}\b(?:less|lower|below|reduce|further|down)|not (?:one|a|even)\b.{0,20}\b(?:less|lower|rupee|word)|can't go|no less|rob(?:bing)?|loot)\b|आख़िरी|आखिरी|नामुमकिन|फ़ाइनल|फाइनल|लास्ट|(?:कम|नीचे) (?:नहीं|में नहीं|ना)|और (?:मत|कम मत)|लूट|"
                       r"చివరి|ఫైనల్|లాస్ట్|తగ్గ(?:దు|ించలే|ించను|లే)|ఇంక అడగ|దోచ", re.I)
# They want an address or a number, which we never have.
CONTACT = re.compile(r"\b(?:send|give|share|tell|what(?:'s| is)|need|whatsapp)\b.{0,25}\b(?:address|location|(?:phone|mobile|contact) number|number)\b|(?:address|location|number|पता|एड्रेस|लोकेशन|नंबर)\S* .{0,15}(?:भेज|दे दो|दीजिए|दे दीजिए|बता|क्या है|चाहिए)|"
                     r"(?:address|location|number|అడ్రస్|లొకేషన్|నంబర్|నెంబర్)\S* .{0,15}(?:పంప|ఇవ్వ|చెప్ప|ఏంటి|ఏమిటి|కావాలి)", re.I)
# "We can do it", "a bed is free". A bare "yes" is left out: on the phone it is often only a hello.
CAN_DO = re.compile(r"\b(?:we|i) (?:can|will) (?:do|come|send|manage)\b|\b(?:is|are) (?:free|available|vacant)\b|\bit(?:'s| is) possible\b|हो जा(?:ए|ये)गा|मिल जा(?:ए|ये)गा|(?:खाली|ख़ाली|available|उपलब्ध) (?:है|हैं)|कर (?:देंगे|दूँगा|दूंगा|सकते हैं)|भेज (?:देंगे|दूँगा|दूंगा)|"
                    r"చేయగల|చేస్తా|వస్తా|పంపిస్తా|పంపుతా|(?:ఖాళీ|ఖాళీగా|available|అందుబాటులో) (?:ఉంది|ఉన్నాయి)|అవుతుంది", re.I)
# "No extra charges" beside a yes is part of the yes
NO_EXTRA = re.compile(r"\b(?:there(?:'s| is| are) )?(?:no|nothing|without any)\s+(?:(?:(?:other|more|hidden|separate|additional|extra|else)\b\s*)+(?:charges?|costs?|fees?|money|payments?)?|(?:charges?|costs?|fees?))(?!\w)|"
                      r"(?:(?:अलग से|ऊपर से|और|कोई|एक्स्ट्रा|extra|अलग) )+(?:(?:चार्ज|charges?|पैसा|पैसे|कुछ|भी) )*नहीं(?: (?:है|लगेगा|लगता|देना))?|"
                      r"(?:వేరే|విడిగా|అదనంగా|extra|ఎక్స్‌ట్రా|ఇంకేమీ) ?(?:(?:ఛార్జీ\S*|చార్జీ\S*|charges?|ఏమీ|ఏం|ఏవీ) )*(?:లేదు|లేవు|ఉండదు|ఉండవు|అక్కర్లేదు)", re.I)
WITH_IT = re.compile(r"\b(?:with|includ\w*|along with|in it|in this|in that)\b|के साथ|इसी में|मिला ?(?:के|कर)|समेत|शामिल|కలిపి|తో (?:సహా|కలిపి|పాటు)|ఇందులో", re.I)
JOINED = re.compile(rf"\W*(?:plus|and|और|aur|\+|प्लस|ప్లస్|మరియు){WORD_END}", re.I)
REPEATS = {"plus", "and", "each", "every", "one", "time", "month", "day", "visit", "और", "aur", "प्लस", "final", "last", "fixed", "nothing", "less", "lower"}
ALSO = re.compile(rf"\b(?:also|too|as well)\b|{whole('भी')}|కూడా|{whole('ఇంకా|అదనంగా')}", re.I)
MONEY = re.compile(r"₹|\brs\b|rupees?|\bextra\b|\bfixed\b|रुपये|रुपए|రూపాయ", re.I)
UNITS = {"month": r"month|महीन|నెల", "day": r"\ba day\b|\bper day|\bdaily|रोज़|रोज|हर दिन|రోజు", "visit": r"\b(?:a|per|each|every) visit|हर विज़िट|ప్రతి విజిట్", "once": r"\bone[- ]time\b|\bonce\b|एक बार|ఒకసారి"}
ALL_TOLD = re.compile(r"\b(?:in )?total\b|कुल|टोटल|పూర్తిగా|టోటల్", re.I)
MONTHS = re.compile(r"\b(?:\d{1,2}|one|two|three|half a) months?\b(?:'s? rent)?", re.I)
PENALTY = re.compile(r"\blate (?:fees?|fines?|entry|coming|charges?|night)\b|penalt|\bfines?\b|damage(?! (?:waiver|cover|insurance|protection))|cancel", re.I)
OTHERWISE = re.compile(r"(?:quality|क्वालिटी|बात|मामला|चीज़|విషయం|క్వాలిటీ) ?(?:तो |ही |एकदम )?(?:अलग|వేరే)|\bis (?:something )?(?:different|separate) (?:thing|quality|matter)", re.I)      # "my quality is another thing" is no charge
OKAY_THEN = re.compile(rf"\W*(?:(?:okay|ok|alright|fine|done|yes,? (?:okay|ok|done|fine)){WORD_END}|(?:ठीक है|चलो ठीक|चलिए ठीक|हाँ ठीक|हो जाएगा|డన్|సరే|ఓకే|అలాగే){WORD_END})", re.I)
NOT_YET = re.compile(r"\b(?:talk|see|check|think|look|leave|if|less|lower|more|reduce|final|last|rate|price)\b|देख|सोच|बात|कम|रहने|फिर|మాట్లాడ|చూ|ఆలోచ|తగ్గ|వద్దు|వదిలే|అయితే", re.I)
CLAUSES = re.compile(r"[.,;!?।\n]+|\s(?=(?:but|only|except|just)\b)|\s(?=(?:लेकिन|मगर|पर|सिर्फ़|सिर्फ|बस|కానీ|కాని)(?:\s|$))", re.I)
PLAIN_NO = re.compile(rf"\b(?:no|not|but|only|sir|madam)\b|{whole('नहीं|नही|जी|లేదు|కాదు|అండి')}", re.I)
VERE = re.compile(r"వేరే|వేరు|విడిగా")
APART = re.compile(r"\bpaid\b|\bcharge(?:d|able)?\b|\bon your own\b|\byourself\b|\boutside\b|బయట|వేరే|వేరు|ఇవ్వ|बाहर|खुद|ख़ुद", re.I)
THE_REST = re.compile(r"\b(?:the )?(?:rest|remaining)\b|\b(?:everything|all) else\b|\ball (?:the )?other\b|\b(?:the )?others\b|बाकी|बाक़ी|మిగతా|మిగిలిన", re.I)
IS_IN_IT = re.compile(r"\b(?:includ\w*|covered|in (?:it|this|that|the (?:price|rent)))\b|शामिल|इसी में|इसमें|इस में|मिला ?(?:के|कर)|इंक्लूड|కలిపే|కలిపి|ఇందులో|ఇన్‌క్లూడ్|ఇంక్లూడ్", re.I)
EXCEPT = re.compile(r"\b(?:except|excluding|apart from|other than|besides)\b|के अलावा|के सिवा|తప్ప", re.I)
NOT_SURE_YET = re.compile(r"\b(?:may|might|could) (?:be|go|come|change|cost)\b|\b(?:around|about|approx\w*|roughly|not sure|i think|let(?:'s| us| me) (?:see|check|ask|think)|we(?:'ll| will) see)\b|लगभग|करीब|क़रीब|देखते हैं|देखेंगे|सोच|(?<!मत )(?<!न )(?<!ना )पूछ(?! ?(?:ना|ो|िए)? ?मत)|దాదాపు|సుమారు|చూద్దాం|చూస్తా|అడిగి|అనుకుంట", re.I)
HEDGES = re.compile(r"\b(?:maybe|perhaps|depends|probably|mostly|almost|let me check|will see)\b|शायद|देखना पड़ेगा|బహుశా", re.I)
NO_LONGER = re.compile(r"\b(?:var(?:y|ies)|depend\w*|chang\w*|later|more now|higher|not fixed|not sure)\b|बाद में|बढ़|बदल|తర్వాత|పెరి|మార", re.I)      # an amount that no longer holds
ANNOYED = re.compile(r"\bjok(?:e|ing)\b|\bserious\b|\bha ?ha\b|time ?(?:waste|pass)|wast(?:e|ing) (?:my|our) time|मज़ाक|मजाक|हा ?हा|टाइम (?:ख़राब|खराब|वेस्ट|पास)|फ़ालतू|फालतू|दिमाग|क्या बात कर|జోక్|ఆటలా|టైమ్ వేస్ట్|నవ్వు", re.I)
TOO_LOW = re.compile(r"\b(?:too|very|so) (?:low|less|little)\b|(?:बहुत|इतना|इतने|ज़्यादा|काफ़ी|काफी) (?:ही )?कम|(?:చాలా|అంత|ఇంత) తక్కువ", re.I)
DENIES = re.compile(r"\b(?:no|not|none|only)\b|n't\b|नहीं|नही|मत|सिर्फ|सिर्फ़|లేదు|లేవు|లేం|కుదరదు|కాదు|మాత్రమే|చేయము|చేయం(?!డ)|చేయట్లే|రాము", re.I)
BUDGET = re.compile(r"\bbudget\b|बजट|బడ్జెట్", re.I)
# "What will you give?"
ASKS_OFFER = re.compile(r"\b(?:your|the) budget\b|how much (?:can|will|would|do|are|is) (?:you|they|he|she|the customer) (?:pay|give|want|offer|looking to pay|willing to pay|thinking|ready to pay)|what (?:can|will|would) you (?:pay|give|offer)|what (?:price|rate|amount) (?:do|are|did) you (?:want|expect|have in mind|look)|(?:आप|वो) (?:ही )?(?:कितना|कितने) (?:में )?(?:देंगे|दोगे|दे सक|चाह|सोच)|(?:कितना|कितने) (?:देंगे|दोगे|दे सकते)|बजट|budget (?:क्या|कितना)|మీ (?:budget|బడ్జెట్)|ఎంత (?:ఇస్తారు|ఇవ్వగల|అనుకుంట)|బడ్జెట్", re.I)
MORE = re.compile(r"(?:और|aur) (?:कुछ|kuch) ?(?:पूछ|जान|चाहिए|बताइ|puch|\?|$)|\banything else\b|ఇంకేమైనా|ఇంకా ఏమైనా|\bneed to know anything|any (?:other |more )?(?:doubts?|questions?)\b|\bis (?:it|that) (?:ok|okay|fine|all ?right)\?", re.I)       # "anything else?" wants no answer about the user
# They leave a charge out in words that sound like a no
WILL_NOT_TAKE = re.compile(r"\b(?:won't|will not|not going to|no need to) (?:charge|take|pay)\b|\bno (?:extra |other |more )?(?:charge|fee)s? for\b|नहीं (?:लूँगा|लूंगा|लेंगे|लगेगा|लगेंगे)|मत (?:दो|दीजिए|देना)|తీసుకో(?:ను|ము|ం)|వద్దులే|ఇవ్వక్కర్లే", re.I)
KEEPS = re.compile(r"\bmandatory\b|\bcompulsory\b|\bmust\b|\b(?:can't|cannot|can not|won't|will not|not|nobody|never|no \w+) (?:be |get |gets |is |are )?(?:waive|waived|remove|removed|drop|dropped|free|leave|left)\b|"
                   r"फ्री (?:में )?नहीं|माफ (?:नहीं)|(?:देना|लगता|लगेगा) (?:ही|तो)|ज़रूरी|जरूरी|पड़ेगा|తప్పనిసరి|తప్పదు|కట్టాలి|ఇవ్వాలి|ఉచితం కాదు", re.I)
# Numbers that are not money: a time, a size, a count
NOT_MONEY = re.compile(r"(?!\d[\d,]{2,}\s*(?:month|महीन|నెల|day\b|दिन|రోజు))\d[\d,.]*\s*(?:%|percent|(?:st|nd|rd|th)\b|:\d|am\b|pm\b|o'clock|बजे|గంట|days?\b|दिन|రోజు|months?\b|महीने|నెలలు|years?\b|साल|సంవత్స|hours?\b|घंट|minutes?\b|मिनट|నిమిష|km\b|sq|feet\b|ft\b|watts?\b|tons?\b|टन|litres?\b|people\b|लोग|floors?\b|मंज़िल|units?\b|यूनिट)", re.I)
# A number that is itself a clock time: "9:45", "10 बजे", "7 pm". Never a bare dot ("8.00"), never "तक" or "within"
END = r"(?=$|[\s,.;:?!।'\"-])"
CLOCK = re.compile(rf"\b\d{{1,2}}:[0-5]\d\b|\b\d{{1,2}}\s*(?:बजे|baje|am|pm|o'?clock|గంటలకు){END}", re.I)
# "why 12000?", "12000 क्यों?": the why touches the number
WHY_OF = re.compile(rf"\bwhy\s+(?:₹\s*)?(\d[\d,]*)|(\d[\d,]*)\s*(?:क्यों|क्यूँ|ఎందుకు){END}|(\d[\d,]*)\s+(?:why|kyon?|kyu)\b", re.I)
# A charge named in the words: then an amount equal to our offer is that charge, not a comment on our offer
NAMES_CHARGE = re.compile(r"\b(?:advance|deposit|ac|a\.c\.|electricity|current|bill|maintenance|fee|charges?|food|mess|wifi|laundry|token|booking)\b|एडवांस|डिपॉज़िट|डिपॉजिट|बिजली|मेंटेनेंस|फीस|चार्ज|खाना|एसी|అడ్వాన్స్|డిపాజిట్|కరెంట్|ఫీజు|ఛార్జ్|భోజనం|ఏసీ", re.I)
# "2200 plus 200 visit": the 2200 is without it
ON_TOP = re.compile(r"\bplus\b|\+|\bextra\b|\bseparate(?:ly)?\b|\bon top\b|प्लस|ऊपर से|अलग|एक्स्ट्रा|ప్లస్|అదనం|విడిగా|వేరే|ఎక్స్‌ట్రా|ఎక్స్ట్రా", re.I)
# Questions whose answer is no standing charge, whatever amount is in it. And the ones that are about one
NOT_A_CHARGE = re.compile(r"\bguests?\b|visitors?\b|\bfriends?\b|\bfamily\b|overnight|stay over|\blate\b|\bfines?\b|penalt|cancel|\b(?:last|previous|earlier|other) (?:tenant|person|customer|time)|\bpaid before\b|\bparts?\b|spare|warranty|\bsundays?\b|weekend|holiday|notice|damage", re.I)
LATER_OR_NEW = re.compile(r"\b(?:rent|price|yearly|annual) (?:rise|increase|hike)|\b(?:increase|hike)\b|^(?:a )?(?:brand )?(?:new|replacement)\b(?!.*\b(?:charge|fee|connection|install|fit|deliver))", re.I)       # what it costs next year, or to buy another one
# "300, adjusted in the bill": they take it off again, so it is in the price
TAKEN_OFF = re.compile(r"\b(?:adjust(?:ed|able)?|deduct(?:ed|ible)?|waived?|credited|subtracted|taken off)\b[^.;]{0,30}\b(?:bill|total|price|amount|repair|work|job|charge|it)\b|\b(?:adjusted|deducted|waived)\b|"
                       r"(?:बिल|टोटल|total|bill) में (?:से )?(?:adjust|एडजस्ट|कम|काट|घट|माइनस|minus)|एडजस्ट हो|బిల్లులో (?:adjust|అడ్జస్ట్|తగ్గ|కలిపే)|అడ్జస్ట్ (?:చేస్తా|అవుతుంది)", re.I)
NOT_OFF = re.compile(r"\b(?:not|never|won't be|isn't|cannot be|can't be)\b[^.,;]{0,12}\b(?:adjust|deduct|waive|credit|subtract|taken)|(?:एडजस्ट|adjust|कम|माइनस|काट)\S* (?:नहीं|नही)|(?:అడ్జస్ట్|adjust)[^.,;]{0,12}(?:లేదు|చేయ[మం]|కాదు)", re.I)
A_CHARGE = re.compile(r"electric|\bcurrent\b|\bbijli\b|maintenance|\bcharges?\b|\bfees?\b|clean|water|laundry|parking|wi-?fi|internet|\bgst\b|\btax|\blift\b|service|\bfood\b|meals?\b", re.I)
MAYBE = re.compile(r"\bif\b|\bunless\b|\bwhen\b|\bafter\b|\bon (?:sun|satur)days?\b|\bon (?:weekends?|holidays?)\b|\babove\b|\bbeyond\b", re.I)
CAP = re.compile(r"\bup ?to\b|\bmax(?:imum)?\b|\bat most\b|\bwithin\b|\blimit\b", re.I)
IS_EXTRA = re.compile(r"(?:^|[.,;!]\s*|\b(?:and|also|plus|but|only)\s+)(?:the |a |an )?([a-z]+(?: [a-z]+)?) (?:is|are|will be|comes|costs?|charges?(?: (?:is|are))?) (?:charged |paid |billed )?(?:extra|separate(?:ly)?)\b(?=\s*(?:$|[.,;!]|and\b|plus\b))", re.I)
POINTS = {"it", "that", "this", "they", "which", "what", "everything", "nothing", "all", "anything", "something", "one", "price", "rate", "rent", "quality", "matter", "thing", "else", "not", "no"}
DEPENDS = re.compile(r"\bdepend|\bafter (?:check|see|look|open)|\bif needed\b|\bwhat(?:ever)? (?:it needs|is needed)|देखने के बाद|देख ?कर|खोलने के बाद|चेक करने|చూశాక|చూసిన తర్వాత|చూస్తే", re.I)
# "All meals", "both times", "सबसे कम": all of one thing, not all there is to pay
# "That's all", "the lowest of all", "for all my tenants", "not with everything": an "all" that says nothing about the charges
OTHER_ALL = re.compile(r"\b(?:that(?:'s| is| will be)|at|after|above|of|for|to|from) (?:all|everyone|everybody|both)\b(?: (?:my|our|the))?|\ball (?:my|our|the) (?:other )?(?:tenants|guests|customers|people|boys|girls|students)\b|\bnot (?:with |for )?(?:everything|all)\b|"
                       rf"{WORD_START}सब ?(?:से|को|के लिए){WORD_END}|सब (?:कुछ )?(?:मिला ?(?:के|कर) )?(?:नहीं|नही)|पूर[ाे] (?:महीन|साल|दिन)|(?:అందరి|అన్నిటి|అన్నింటి)\S*|అన్నీ (?:కలిపి )?(?:కాదు|లేదు)|మొత్తం (?:నెల|మీద తక్కువ)", re.I)
# "All right, 5500", "सब ठीक है, 5500", "అన్నీ చెప్పాను, 5500": the same beside an amount
ALL_BUT_NOT_IT = re.compile(r"\ball ?right\b|\ball (?:okay|ok|good|fine|set|done|over|the best|the (?:time|year|month)|year|month|day)\b|\b(?:we|you|they|us|them) all\b|\ball (?:pay|give|take|stay)\b|"
                            r"\b(?:all|both)(?: (?:of )?(?:the|my|our|your|these|those|of|two|three))* (?:rooms?|beds?|floors?|places?|houses?|flats?|shops?|areas?|people|persons?|boys?|girls?|guys|men|women|students?|tenants?|guests?|customers?|others?|them|us|you)\b(?! included)|"
                            r"\b(?:told|tell|telling|said|explained|know|knows|finished|sold|see|saw|leave|forget) (?:(?:you|him|her|them|me|already) )*(?:everything|all|both)\b|\beverything(?: (?:is|has|was|got|gets|are)|'s) (?:(?:been|become|gone|very|so|too|really|just|now|already) )*(?:costly|expensive|dear|high|up|fine|okay|ok|good|clean|new|ready|settled|clear|told|finished|over|gone|booked)\b|"
                            r"\btotal (?:rent|room rent)\b|"
                            rf"{WORD_START}सब ?(?:का|की|के){WORD_END}|सब(?: कुछ)? (?:लोग|लड|बंदे|जगह|रूम|कमर|ठीक|बढ|अच्छा|सही|छोड|बता|बोल|कह|समझा|महंगा|महँगा|देते|यही|पता|हो गया)\S*|"
                            r"दोनों (?:के लिए|का|की|के|को|लोग|लड|बंदे|जन|रूम|कमर)\S*|पूरा (?:पक्का|फिक्स|फ़िक्स|भरोसा|किराया|रेंट)|(?:किराया|रेंट) (?:₹?[\d,]+ )?पूरा(?! मिला)|(?:कुल|टोटल) (?:किराया|रेंट)|"
                            r"అంతా (?:అయి|బాగ|ఓకే|సరే|చెప్ప|ఖరీదు|రెడీ)\S*|అన్నీ (?:చెప్ప|బాగ|అయి|తెలుసు|ఖరీదు|రూమ|రూమ్|రూము|గదు)\S*|రెండూ (?:రూమ|రూమ్|రూము|గదు)\S*|(?:సంవత్సరం|నెల|రోజు|ఏడాది) అంతా|(?:మొత్తం|టోటల్) (?:అద్దె|రెంట్)", re.I)
# The whole answer to "is that with everything?"
THAT_IS_IT = re.compile(rf"(?:\W*(?:(?:it(?:'s| is)|that is|sir|madam|bhai|price|rate|is|hai|जी|है|हैं|एकदम|बिल्कुल|बिलकुल|सर|मैडम|भाई|रेट|अंडी|అండి|రేటు|సార్|మేడం|అమ్మా){WORD_END}\W*)*"
                        rf"(?:fixed|fix|final|confirm(?:ed)?|pakka|sure|definite(?:ly)?|exactly|settled|that(?:'s| is) (?:all|it|final)|only that|पक्का|पक्की|पक्के|फिक्स|फ़िक्स|फिक्स्ड|फ़िक्स्ड|फाइनल|फ़ाइनल|बस इतना(?: ही)?|इतना ही|ఖాయం|అంతే|ఫిక్స్|ఫిక్స్‌డ్|ఫిక్స్డ్|ఫైనల్|పక్కా|కన్ఫర్మ్){WORD_END}"
                        rf"\W*(?:(?:sir|madam|bhai|price|rate|hai|है|हैं|जी|सर|मैडम|भाई|रेट|समझो|అండి|అండీ|రేటు|సార్|మేడం|అమ్మా|అనుకోండి){WORD_END}\W*)*)+", re.I)
ALL_OF_ONE = re.compile(r"\b(?:all|both)\s+(?:(?:the|your|of|three|two|[23])\s+)*(?:meals?|foods?|times?|days?|persons?)\b|सब ?से(?= )|(?:सब|दोनों|तीनों) (?:टाइम|वक़्त|वक्त|समय|खाना|खाने)(?: का)?|(?:అన్ని|రెండు|మూడు) (?:పూటలా?|భోజనా\w*)", re.I)
EVERYTHING = re.compile(rf"\ball(?:[- ]in|[- ]inclusive| included)?\b|everything|both|{whole('सब')}|पूरा|दोनों|అన్నీ|అంతా|మొత్తం|రెండూ", re.I)


# "Be quick, I have other calls". Not "no hurry", "a busy road" or "come quickly"
HURRIED = re.compile(r"\bbusy\b|\bhurry\b|\b(?:be|make it|tell|say|speak|talk|ask|come on|bit) (?:me |it |a bit |a little )*(?:quick(?:ly)?|fast)\b|^\W*(?:quick(?:ly)?|fast)\W|\bquick(?:ly)?\W*$|\b(?:other|more) calls\b|\b(?:have|got) (?:some |other |a lot of |lots of )?work\b|\bno time\b|\bdon't have (?:much |the )?time\b|"
                     r"जल्दी (?:से )?(?:बोल|बता|कर|पूछ)|बिज़ी|बिजी|काम है|(?:टाइम|time|समय) नहीं|calls? (?:आ रहे|आ रही)|త్వరగా (?:చెప్ప|మాట్లాడ|అడగ|అడుగ)|బిజీ|పని ఉంది|(?:టైమ్|టైం|time) లేదు|calls? (?:ఉన్నాయి|వస్తున్నాయి)", re.I)
NOT_HURRIED = re.compile(r"\b(?:no|not in a|not in any|without) hurry\b|\b(?:not|never|n't) (?:very |so |that )?busy\b|\bbusy (?:road|street|area|market|place|locality|junction|main road|season|line|time)s?\b|\bquick (?:breakfast|bite|meals?|snacks?|service|wash|walk)\b|\bcome (?:back )?(?:quick(?:ly)?|fast|soon)\b|\bmany calls for (?:this|the)\b|"
                         r"\bno jok(?:e|ing)\b|\bonly (?:for )?serious (?:people|persons?|tenants?|customers?|buyers?)\b|\bserious (?:people|persons?|tenants?|customers?) only\b|"
                         r"(?:कोई )?जल्दी (?:नहीं|नही)|(?:आने|जाने|खाने|बंद होने) का (?:कोई )?(?:टाइम|time|समय) (?:नहीं|नही)|कोई (?:टाइम|time|समय) (?:नहीं|नही)|(?:बिज़ी|बिजी) (?:रोड|सड़क|इलाक|मार्केट)|(?:बिज़ी|बिजी) (?:नहीं|नही)|బిజీ (?:రోడ్|ఏరియా)|బిజీ (?:లేదు|కాదు)|తొందర(?:ేమీ)? లేదు", re.I)


def impatient(words: str) -> bool:
    words = NOT_HURRIED.sub(" ", words)
    return HURRIED.search(words) is not None or ANNOYED.search(words) is not None


def talks_of(item: Item, words: str) -> bool:
    low = words.lower()
    return any(w.lower() in low for w in (*item.words, *item.say.values(), item.label) if w)


_DURATION_IN_ANSWER = re.compile(r"(?:,\s*|\s+and\s+)?\b(\d+)\s*(?:days?|weeks?|months?|years?)\b", re.I)
_ONLY_COND = re.compile(r"(?:,\s*|\s+)\bonly\s+(?:for|on|to|with|in|if)\s+([^,.;!?]+)", re.I)
_COND_STOP = {"the", "a", "an", "of", "to", "is", "are", "be", "all", "your", "their", "this", "that", "it", "they", "you"}


def _clean_answer(answer: str, words: str, english: str = "") -> tuple[str, bool]:
    """Drop duration clauses taken from a clock time (e.g. '6:30 AM' -> '30 days')
    and invented 'only for ...' conditions not present in the owner's words."""
    changed = False
    cleaned = answer.strip()
    def _drop_time_dur(m: re.Match) -> str:
        nonlocal changed
        if is_time_amount(int(m[1]), words, english):
            changed = True
            return ""
        return m[0]
    cleaned = _DURATION_IN_ANSWER.sub(_drop_time_dur, cleaned)
    haystack = f"{words} {english}".lower()
    if is_english(words) or is_english(english):
        def _drop_unheard_cond(m: re.Match) -> str:
            nonlocal changed
            cwords = [w for w in re.findall(r"[a-z]+", m[1].lower()) if len(w) > 2 and w not in _COND_STOP]
            if cwords and not any((w in haystack or (len(w) > 3 and w.rstrip("s") in haystack)) for w in cwords):
                changed = True
                return ""
            return m[0]
        cleaned = _ONLY_COND.sub(_drop_unheard_cond, cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,;")
    return cleaned, changed


def _heading(text: str) -> str:
    return text[:1].upper() + text[1:]


def _content(text: str) -> set[str]:
    """The words that say something, to see whether an answer tells anything new."""
    return {w for w in re.findall(r"[^\W_]+", text.lower()) if w not in LITTLE}


def _is_question(words: str) -> bool:
    """A real question, not a "hello?" or a "what?"."""
    rest = [w for w in re.findall(r"[^\s,.;:!?।]+", words.lower()) if w not in HUH]
    return bool(rest) and (("?" in words) or QUESTION.search(words) is not None)


ASKS_TO_TELL = re.compile(r"\b(?:tell|share|send|give|let) (?:me|us)\b|\bneed to know\b|बता|చెప్ప", re.I)
HUH = set("hello hi hey what huh sorry sir madam wait yes no ok okay haan ji kya हैलो हेलो क्या हाँ जी भाई अरे హలో ఏంటి ఏమిటి అండి ఆ one minute".split())
QUESTION = re.compile(r"\b(?:who|what|when|where|which|why|how|does|do they|is (?:he|she|it)|are they|kaun|kab|kahan|kitne|kis)\b|कौन|कब|कहाँ|कितन|किस|कैस|क्या|ఎవరు|ఎప్పుడు|ఎక్కడ|ఎంత|ఏమి|ఏం|ఎలా|ఎన్ని", re.I)
LITTLE = set("a an the is are was be it its it's they them their he she his her who for of to in on at and or with from by this that have has had will would need needs want wants looking yes no so well sir madam please s re".split())


FOREIGN = re.compile(r"[\u0900-\u0d7f]")


def is_english(text: str | None) -> bool:
    """The translation is sometimes the original sentence again."""
    return bool(text) and not re.search(r"[\u0900-\u0d7f]", text)


def _early(ask: dict) -> str:
    """Two questions are the same if every word in them is."""
    return json.dumps(ask, ensure_ascii=False, sort_keys=True)


class Call:
    def __init__(self, client, brief: Brief, place: Place, board: Board, practice: bool = False, too_much=None, translate=None):
        """`practice`: the other side is an AI, or a person who has just read on their screen that an AI is calling and that
        the call is recorded. Only then the opening leaves that out. Asked, it always says so.
        `too_much`: says yes or no to an amount. A call may know that a price is over the private limit, never what the limit is."""
        self.too_much = too_much or (lambda amount: False)
        self.translate, self.switch, self.switched = translate, Switch(place.lang), False
        self.getting: asyncio.Future | None = None       # the brief in another language, when they speak one
        self.style = sum(map(ord, place.id)) % 4
        self.usual = usual_for(brief)
        self.offer: int | None = None           # the last amount we named ourselves
        self.offer_total: int | None = None     # what they asked when we named it. Only a lower price than that lets us go up
        self.stopped_haggling = False
        self.left = False                       # we said no and they did not come down
        self.first_ask: int | None = None
        self.asked_our_offer = False
        self.reacted_at = 0
        self.reacted = None, ("", "")
        self.annoyed = False                    # our first offer did not go down well: the next one goes up more
        self.reaction = False                   # does the line being made begin with "okay" and the like?
        self.insisted = False                   # we asked once more after a "final" that was over the target
        self.heard_turns = 0
        self.clashes: list[str] = []            # what they said differently before, and we have not asked about yet
        self.last_words = 0                     # times they said this is as low as they go, or that they have no time: after the second we stop
        self.heard_us = False                   # they did not ask what we want: no need to say it all again
        self.raise_to: int | None = None        # they put the total up and we have not asked about it yet
        self.last_total: int | None = None      # the last one we knew, also after a turn we could not make sense of
        self.first_total: int | None = None     # the first full total, to show what came off it
        self.lowest: dict[tuple, int] = {}      # the lowest total so far, for each set of things it covered
        self.disclosed: set[tuple] = set()      # charges first named when we asked what else there is to pay
        self.truth = ("", "")                   # they asked who is calling, or about recording: the next line begins with the answer
        self.practice = practice
        self.client, self.place, self.board = client, place, board
        self.brief = brief = replace(brief, limit=None)          # nothing in a call can say or pass on what it does not know
        self.facts = Facts(covers={i.id: Cover() for i in brief.must_include}, usual={u.label: None for u in self.usual})
        self.schema = heard_schema(brief)
        self.prompt = listen_prompt(brief, place.lang)
        self.history: list[dict] = []     # {"who": "us" | "them", "text": ..., "move": ...}
        self.asked: dict[str, int] = {}
        self.estimated: set[int] = set()   # "by the meter, around 900", in their last words: explained, and in no total
        self.bargained: list[str] = []
        self.early: dict[str, asyncio.Future] = {}       # answers of a model that were asked for before we were sure of the question
        self.unused: set[asyncio.Future] = set()         # the same, not answered yet
        self.guesses = 0                  # how many of those this turn: they are paid for
        self.mention = to_mention(brief)  # the user's own quote, when it can't be compared
        self.told: set[int] = set()       # other places' prices we have already mentioned here
        self.last_rival: Quote | None = None
        self.late_rival = False
        self.accepted_offer = False
        self.refused = 0                  # times in a row they did not come down
        self.paired: set[str] = set()     # questions asked two at a time: worth asking again if only one was answered
        self.asked_back: set[str] = set()       # they answered these with a question of their own: worth asking again too
        self.last_amount: int | None = None
        self.bare: int | None = None            # their new price after a total for everything, without a word about the rest
        self.others: list[str] = []             # what of the rest is still open, once they named a part of it
        self.offered_at: int | None = None      # what they asked when we last bargained
        self.heard_numbers: set[int] = set()
        self.earlier: set[int] = set()          # the same, before their last words
        self.dropped: list[str] = []      # things the model noted that the words did not support
        self.asked_for_booking = False
        self.told_about: set[str] = set()       # words of what we have said about the user: nothing is told twice
        self.unanswered: list[str] = []         # what they wanted to know about the user and we could not say
        self.price_after_looking = False
        self.said_other_day = False
        self.guessed_all_in = False             # one number in answer to a full price: say it back before relying on it
        self.outcome = "in progress"
        self.said_bye = False
        self.place_turns = 0
        self.read_back_unanswered = False
        self.reconfirm_total: int | None = None
        self.unclear = 0                    # times in a row that both of us were talking
        self.no_more = False                # a "no" while we were talking: we stop asking for less
        self.confirmed: tuple | None = None      # the amount, what it covers and the other charges, as last read back
        self.news = True                         # did this call change what we know? Not yet, when we ring someone back
        self.learned = False                     # or, with the same price, anything beside it: a deposit, what is included
        self.earlier_deal: Facts | None = None   # what we had noted when they put the price up, for "the first one"
        self.trust: trust.Check | None = None
        self.nudges: list[tuple[dict, dict]] = []      # what the user added during the call and we have not said yet: the words, and how it stands

    # ---- what we know -------------------------------------------------

    @property
    def covers(self) -> tuple[str, ...]:
        """The must-have items that `amount` pays for."""
        return tuple(sorted(k for k, c in self.facts.covers.items() if c.state == "included" or (c.state == "extra" and (c.cost is not None or c.percent is not None))))

    @property
    def covers_all(self) -> bool:
        return len(self.covers) == len(self.brief.must_include)

    @property
    def has_extras(self) -> bool:
        return any(c.state == "extra" for c in self.facts.covers.values())

    @property
    def amount(self) -> int | None:
        """What the user would really pay: the price plus the extras they need."""
        f = self.facts
        if f.price is None:
            return None
        extra = [c for c in f.covers.values() if c.state == "extra"]
        return f.price + sum(c.cost or 0 for c in extra) + round(sum(f.price * (c.percent or 0) / 100 for c in extra))

    @property
    def extra(self) -> int:
        """Rupees on top of `amount` that they named as other charges, for the same month, day or job as the price."""
        return self.reckon().beside if self.amount else 0

    @property
    def standing(self) -> list[Charge]:
        """Every charge they named on any call and did not take back, wherever it was noted."""
        f = self.facts
        out, named = list(f.charges or ()), " ".join(c.name for c in f.charges or ()).lower()
        separate = [u.label for u in self.usual if f.usual.get(u.label) == "extra"] + [label for label, answer in f.answers.items() if changed.is_extra(answer) and not NOT_A_CHARGE.search(label) and (not DEPOSIT.search(label) or BY_USE.search(label))]
        for q in self.brief.questions:          # "1500 a month fixed", noted as the answer about electricity
            if (c := self._charge_in(q)) and not (c.amount and _key(c.name) in map(_key, f.folded)) and (c.amount or _key(c.name) not in [_key(x.name) for x in out]):
                same = [x for x in out if same_charge(x, c)]
                out = [x for x in out if x not in same] + [max([c, *same], key=lambda x: (x.clear, x.amount or 0))]
        named += " " + " ".join(c.name for c in out).lower()
        out += [Charge(label) for label in dict.fromkeys(separate) if label.lower() not in named and _key(label) not in [_key(c.name) for c in out]]
        return [metered(c, f.meter, f.own_meter) for c in out]

    def _charge_in(self, q: Question) -> Charge | None:
        """The charge in an answer to a question of the user's: an amount with what it is for, or only that it is paid apart."""
        answer = self.facts.answers.get(q.label) or ""
        if DEPOSIT.search(f"{q.label} {q.ask['en-IN']}") and not BY_USE.search(q.label) or "only when it applies" in answer:
            return None
        name = "Electricity" if re.search(r"electricity|\bcurrent\b|\bbijli\b|light bill|power bill", q.label, re.I) else q.label
        about = f"{q.label} {q.ask['en-IN']}"
        if NOT_A_CHARGE.search(about) or LATER_OR_NEW.search(q.label) or TAKEN_OFF.search(answer) and not NOT_OFF.search(answer):
            return None
        found = [n for n in numbers(NOT_MONEY.sub(" ", answer)) - percents(answer) if n >= 20]
        # "included, up to 500 a month" and "300 if a guest stays" are told as they were said. They are not on top of the price
        beside = [p for p in re.split(r"[;!?।]+|[.,](?!\d)|\b(?:but|and)\b", answer) if numbers(p) & {*found} and not MAYBE.search(p) and (NOT_IN_IT.search(p) or ON_TOP.search(p) or not INCLUDED.search(re.sub(r"\bnot includ\w*", " ", answer, flags=re.I)) and (A_CHARGE.search(about) or MONEY.search(p) and not CAP.search(p)))]
        per = [k for k, x in UNITS.items() if re.search(x, answer, re.I)]
        if len(found) == 1 and beside and not CAP.search(beside[0]) and (per or q.kind == "amount" or MONEY.search(answer) or re.fullmatch(r"\W*\d[\d,]*\W*", answer) and re.search(r"\b(?:charges?|fees?|costs?|extra)\b", about, re.I)):
            return Charge(name, found[0], per[0] if len(per) == 1 else "once" if not per and self.brief.per == "job" else "unclear")
        return Charge(name) if changed.is_extra(answer) or beside and BY_USE.search(q.label) else None

    def reckon(self, price: int | None = None) -> Total:
        """What this price, or theirs, comes to with all that stands. Every amount we accept, name, keep or show is from here."""
        return total(self.amount if price is None else price, self.standing, self.brief.per)

    @property
    def separate(self) -> tuple[Charge, ...]:
        """Paid beside every amount and never in it: electricity by the meter, one payment beside a rent, parts if they are needed."""
        return self.reckon().separate

    @property
    def too_high(self) -> bool:
        """What they ask, as far as we know it, is over the user's private limit."""
        return bool(self.so_far and self.too_much(self.so_far))

    @property
    def agreed(self) -> bool:
        """They said yes to a price, all that is paid beside it is known, and it is within the limit."""
        return bool(self._firm_now() and self.trust and self.trust.verdict == trust.SUPPORTED and self.total and not self.too_high)

    @property
    def so_far(self) -> int | None:
        """What they last asked and every charge still standing, as far as amounts are known."""
        return self.reckon().so_far if self.price_is_clear else None

    @property
    def total(self) -> int | None:
        """The one current total, or None while any charge is left out of it."""
        return self.reckon().whole if self.price_is_clear else None

    @property
    def terms(self) -> tuple:
        """Everything a yes at the end has to be about."""
        return self.amount, self.covers, tuple(self.standing)

    @property
    def price_is_clear(self) -> bool:
        """We know the price and exactly what it covers, so the number means something."""
        return self.facts.price is not None and not self.muddled and not self.whose and all(
            c.state in ("included", "none") or (c.state == "extra" and (c.cost is not None or c.percent is not None)) for c in self.facts.covers.values())

    whose = property(lambda self: self.facts.whose, lambda self, value: setattr(self.facts, "whose", value))
    muddled = property(lambda self: self.facts.muddled, lambda self, value: setattr(self.facts, "muddled", value))

    def for_all(self, amount: int) -> int:
        """For all of them: exactly what they said, where the price for one was worked out from that."""
        f, n = self.facts, self.brief.count or 1
        return (amount - f.price) * n + f.whole if self.uneven else amount * n

    @property
    def uneven(self) -> bool:
        """The price for one had to be rounded up."""
        f, n = self.facts, self.brief.count
        return bool(n and f.whole and f.price and f.whole % n and group.each(f.whole, n) == f.price)

    # ---- speaking -----------------------------------------------------

    def _single_total_extras(self) -> list[Charge] | None:
        """For a one-time job with clear one-time extras, return them so we read back one total instead of two parts.
        Monthly prices (or any unclear/separate charge) stay as two parts."""
        b = self.brief
        if b.per != "job" or b.count or self.separate or not self.total or not self.extra:
            return None
        extras = [c for c in self.standing if not c.deposit]
        if not extras or not all(c.clear and c.per == "once" for c in extras):
            return None
        return extras

    def _known_charge_amounts(self) -> tuple[int, ...]:
        """Amounts of charges already named and counted in our call (e.g. stairs 500 already inside 8700)."""
        found = {c.cost for c in self.facts.covers.values() if c.cost}
        for c in self.standing:
            if c.clear and c.amount and not c.deposit and in_unit(c, self.brief.per, self.facts.price) is not None:
                found.add(c.amount)
        for q in self.brief.questions:
            if (c := self._charge_in(q)) and c.clear and c.amount and not c.deposit and in_unit(c, self.brief.per, self.facts.price) is not None:
                found.add(c.amount)
        return tuple(sorted(found))

    def _words(self, lang: str, move: str, amount: int | None = None, covers: tuple[str, ...] | None = None, pick: int = 0, plain: bool = False, separate: tuple = (), rival: Quote | None = None) -> str:
        """The fixed line for this move, in one language. `separate`: what the amount leaves out, and we say so."""
        b = self.brief
        if move.startswith("ask:"):
            return next(q.ask[lang] for q in b.questions if q.label == move[4:])
        blanks = dict(want=b.want_in.get(lang) or b.want, in_area=in_area(lang, b.area_in.get(lang) or b.area, b.area.lower() not in b.want.lower()), how_much=group.asking(lang, b, telugu_visit(HOW_MUCH[lang][b.per], lang, f"{b.want} {b.want_in.get(lang, '')}")), charge_per=CHARGE_PER[lang][b.per])
        blanks |= dict(can_you=b.first_ask.get(lang) or CAN_YOU[lang][b.kind], who=b.who or SOMEONE[lang], reason=b.reason.get(lang, ""), when="".join(f", {x}" for x in (group.how_many(lang, b), b.when_in.get(lang)) if x), **group.blanks(lang, b))
        if amount is not None:
            blanks["price"], blanks["amount"] = price_text(lang, amount, b.per, f"{b.want} {b.want_in.get(lang, '')}"), f"₹{rupees(amount)}" if move == "for_one" else price_text(lang, amount, b.per, f"{b.want} {b.want_in.get(lang, '')}") if lang == "en-IN" else f"₹{rupees(amount)}"
            if b.count and move != "for_one":
                blanks["price"] = group.price_for_one(lang, b, blanks["price"])
                blanks["amount"] = blanks["price"] if lang == "en-IN" or b.per == "piece" and move in OFFERS else group.price_for_one(lang, b, blanks["amount"]) if move in OFFERS else blanks["amount"]
            if move == "confirm" and not plain:
                if self.uneven:
                    blanks["price"] = group.about(lang, blanks["price"])
                if not self.extra and (whole := group.text_for_all(lang, b, self.for_all(amount))) if b.count else "":
                    blanks["price"] += f", {whole}"
        if covers is not None and move != "for_one" and not (move in OFFERS[:2] and self.covers_all and not self.has_extras):       # an offer names what is in it only if some places leave it out
            blanks["covers"] = covers_text(lang, [i.say[lang] for i in b.must_include if i.id in covers], [i.say[lang] for i in b.must_include if i.id not in covers])
        if move == "all_in" and amount is not None and lang in IS_IT_ALL:
            others = by_name(self.others, lang) if self.others else None
            return IS_IT_WITH[lang].format(blanks["price"], others) if others else IS_IT_ALL[lang].format(blanks["price"])
        if amount is not None and (move in OFFERS or move == "confirm" and not plain) and self.facts.folded and lang in WITH_ALL:
            blanks |= {k: WITH_ALL[lang].format(blanks[k]) for k in ("price", "amount")}
        if amount is not None and separate:
            blanks |= {k: beside_it(blanks[k], separate, lang) for k in ("price", "amount")}
        ours = [(i.say[lang], self.facts.covers[i.id]) for i in b.must_include if self.facts.covers[i.id].state == "extra"]
        if move == "confirm" and not plain and ours and not b.count and self.facts.price and all(c.cost for _, c in ours) and amount == self.facts.price + sum(c.cost for _, c in ours):
            blanks["price"] = in_parts(lang, self.facts.price, [(name, c.cost) for name, c in ours], blanks["price"])       # so that they hear their own price in it
            if all(c.state in ("included", "extra") for c in self.facts.covers.values()):
                inside = [i.say[lang] for i in b.must_include if self.facts.covers[i.id].state == "included"]
                blanks["covers"] = covers_text(lang, inside, []) if inside else ""
        extras = [c for c in self.standing if not c.deposit]
        if move == "confirm" and extras and not plain:
            if one_extras := self._single_total_extras():
                one_total = self.total
                blanks["price"] = price_text(lang, one_total, b.per, f"{b.want} {b.want_in.get(lang, '')}")
                inside = [i.say[lang] for i in b.must_include if self.facts.covers[i.id].state == "included" or (self.facts.covers[i.id].state == "extra" and self.facts.covers[i.id].cost)]
                extra_names = [n for c in one_extras if (n := by_name([c.name], lang))]
                names = list(dict.fromkeys([*inside, *extra_names]))
                if names:
                    blanks["covers"] = covers_text(lang, names, []) if inside else (f"with {together(lang, names)}" if lang == "en-IN" else covers_text(lang, names, []))
            else:
                move = "confirm_extra"
                if self.separate:
                    blanks["price"] = not_total(lang, blanks["price"])
                blanks["extra"] = spoken(extras, lang, b.per, self.amount)
        name, _, item = move.partition(":")
        if name == "covers":
            blanks["item"] = together(lang, [i.say[lang] for i in [*self._unknown(), *self._usual_unknown()]])
        elif name == "include":
            blanks["item"] = sweetener(b).say[lang]
        elif name == "climb" and self.has_extras and covers:        # "7,000" alone could be the room or the room with food
            for key in ("price", "amount"):
                blanks[key] = f"{blanks[key]}, {blanks['covers']}" if lang == "en-IN" else f"{blanks['covers']} {blanks[key]}"
        elif name == "went_up":
            if self.separate:
                blanks |= {k: not_total(lang, blanks[k]) for k in ("price", "amount")}
            blanks["before"] = f"₹{rupees(self.facts.raised_from)}"
        elif name == "changed":
            c = next(c for c in self.facts.changed if c["key"] == item)
            if c.get("same_turn"):
                name = "either"
                blanks |= changed.blanks(item, b, tuple(c["was"]), tuple(c["now"]), lang)
            else:
                blanks |= changed.blanks(item, b, tuple(c["was"]), changed.told(self.facts, b)[item], lang)
        elif name == "details":
            blanks["details"] = together(lang, self._details(lang))
        elif name == "available" and self.heard_us:
            name = "available_short"
        elif name == "ease":
            blanks["less"] = next(q.less[lang] for q in b.questions if q.label == item)
        elif item:
            blanks["item"] = next(i.say[lang] for i in b.must_include if i.id == item)
        if name in ("for_one", "changed") and name not in LINES[lang]:       # people know the English too
            return line("en-IN", name, pick, **{**blanks, **group.blanks("en-IN", b), "amount": f"₹{rupees(amount or 0)}"})
        if rival and name in ("rival", "why_not"):
            if lang == "en-IN":
                verb = "has agreed to" if rival.agreed else "is offering"
                price = ", ".join(x for x in (blanks["price"], blanks["covers"]) if x)
                return f"Another place {verb} {price}. Can you do better?"
            if lang in ("hi-IN", "te-IN"):
                pick = 1 if rival.agreed else 2
            name = "rival"
        return line(lang, name, pick, self.place.lang if lang == "en-IN" else None, **blanks)

    def _say(self, *moves: str, amount=None, covers=None, prefix=("", ""), done=False, rival=None) -> Say:
        lang = self.place.lang
        if moves[0] in OFFERS and not (amount and self._fits(amount)):       # no line names an amount of ours without this, whatever chose it
            moves, amount, covers, self.offer = (self._without_an_amount(),), None, None, None
        if amount is not None and covers is None:
            covers = self.covers
        move, texts = moves[0], ([], [])
        separate = [Charge(*x) for x in rival.separate] if rival else self.separate if move in OFFERS else ()
        if prefix == self.reacted[1] and (self.reacted[0] == "down" and move not in MOVES or self.reacted[0] == "good" and move in MOVES):
            prefix = "", ""                     # "a bit more" before we settle, or "that's fine" before we ask for less
        for m in moves:
            pick = self.style + self.asked.get(m, 0) if m != "again" else min(self.asked.get(m, 0), 1)       # places hear different wordings, and so does a second try. "Your voice cut out" once a call at most
            if m == move:
                pick = self._another_start(m, pick, self.truth[0] or prefix[0], lambda n: self._words(lang, m, amount, covers, n, separate=separate))
            for part, g in zip(texts, (lang, "en-IN")):
                part.append(self._words(g, m, amount, covers, pick, separate=separate, rival=rival))
            self.asked[m] = self.asked.get(m, 0) + 1
        text, english = map(" ".join, texts)
        self.paired = (self.paired - set(moves)) | (set(moves) if len(moves) > 1 else set())
        if move != "again":
            self.last_amount = amount
        if move != "ai_reason":                 # which says it by itself
            prefix = self._both(self.truth, prefix)
        self.truth = "", ""
        full, english = f"{prefix[0]} {text}".strip(), f"{prefix[1]} {english}".strip()
        self.history.append(dict(who="us", text=full, move=move, moves=list(moves), line=text, **({"en": english} if lang != "en-IN" else {})))
        if done:
            self.said_bye = True
        return Say(full, move, done, rival, english if lang != "en-IN" else None, aloud(full, lang, self.brief.per))

    def _another_start(self, move: str, pick: int, before: str, words) -> int:
        """The next wording of the same line, if this one begins with the small word we have just begun with."""
        said = [h["line"] for h in self.history if h["who"] == "us"]
        before = STARTS.match(before or (self.history and next((h["text"] for h in reversed(self.history) if h["who"] == "us"), "")) or "")
        begins = lambda text: (m := STARTS.match(text)) and before and m[1].lower() == before[1].lower()
        if not begins(words(pick)):
            return pick
        return next((n for n in range(pick + 1, pick + 5) if not begins(words(n)) and words(n) not in said), pick)

    def _fixed(self, name: str, **blanks) -> tuple[str, str]:
        return tuple(line(g, name, 0, self.place.lang if g == "en-IN" else None, **{**blanks, "who": self.brief.who or SOMEONE[g]}) for g in (self.place.lang, "en-IN"))

    def start(self) -> Say:
        return self._say("open_practice" if self.practice else "open")

    def start_again(self, facts: Facts, target: int) -> Say:
        """Ring back a place we have already spoken to, to ask for a better price. What they told us still stands."""
        self.facts, self.offered_at, self.news = facts, None, False
        self.offer = target = self._allowed_offer(target)          # None too while the last total was not settled
        self.offer_total = facts.price and self.so_far
        self.facts.usual = {u.label: facts.usual.get(u.label) for u in self.usual}
        self.facts.raised_from = None
        if self.so_far and all_clear(self.standing):
            self.first_total = self.last_total = self.so_far
            self.lowest[self.covers] = self.so_far
        hello = self._fixed("hello_again_practice" if self.practice else "hello_again")
        if facts.price and not (self.price_is_clear and all_clear(self.standing)):       # it was open when that call ended: settle it first
            move = "for_one" if self.whose else "all_in" if self.muddled else self._price_question() or "all_in"
            return self._say(move, amount=facts.price if self.whose else None, prefix=hello)
        if not target:                          # with the charges that stand it does not fit: ask for less and name nothing
            self.bargained.append("push")
            return self._say("push", prefix=hello)
        self.bargained.append("budget")
        return self._say("budget", amount=target, covers=tuple(sorted(i.id for i in self.brief.must_include)), prefix=hello)

    def _beside(self, amount: int) -> int | None:
        """What would still be paid on top of an offer of ours, or None while any part of that is not known: then no amount of ours is named at all.
        Every charge needs an amount in the unit of the price. Only a deposit, which comes back, is left out, and what we then name as separate."""
        if self.whose or self.muddled or self.facts.price is not None and not self.price_is_clear or self.facts.folded and self.place.lang not in WITH_ALL:
            return None
        ours, theirs = self.reckon(amount), self.reckon(self.amount or amount)          # 18% of ours, or of what they ask
        return None if ours.left_out or self.facts.folded and theirs.beside else max(ours.beside, theirs.beside)

    def _fits(self, amount: int) -> bool:
        """The last look at an amount of our own: with every charge that stands it is within the target and the private limit. All of them are for one."""
        beside = self._beside(amount)
        return beside is not None and amount > 0 and not self.too_much(amount + beside) and amount + beside <= (self.brief.budget or amount + beside)

    def _without_an_amount(self) -> str:
        drops = any(c.clear and not THE_DEPOSIT.fullmatch(c.name) for c in self.facts.charges or ())
        return "waive" if drops and "waive" not in self.bargained else "push"

    # ---- listening ----------------------------------------------------

    async def hear(self, words: str, clip: str | None = None, timing: list[dict] | None = None, mixed: bool = False, tongue: tuple[str | None, float | None] = (None, None)) -> Say:
        """`mixed`: we were still talking when these words began, so they are unclear and we ask again.
        `tongue`: the language the transcription heard, and how sure it is."""
        self.switched, new = False, None
        self.heard_turns += 1
        if words.strip() and not mixed and self.translate:
            if in_english_letters(words) and (guess := await self._which_language(words)):
                new = self.switch.lean(guess)
            else:
                new = self.switch.hear(words, *tongue)
        if new:
            await self.speak_in(new)
        elif self.translate and self.switch.leaning and not self.getting:       # likely next time: have the words ready
            self.getting = asyncio.ensure_future(self.translate(self.brief, self.switch.leaning))
            self.getting.add_done_callback(lambda done: done.cancelled() or done.exception())
        if not mixed and (TAKES_BACK.search(words) or REJECTS_PRICE.search(words) or CONDITIONAL.search(words) or HEDGES.search(words)
                          or NOT_SURE_YET.search(words) or any(n >= (self.so_far or 0) / 2 for n in numbers(words) - {self.so_far, self.amount})):
            self.board.unsettled.add(self.place.id)      # their price may be changing in these words: nobody else is told the old one meanwhile
        try:
            return await self._hear(words, clip, timing, mixed)
        finally:
            self.board.unsettled.discard(self.place.id)
            self.early.clear()

    # ---- asking the model early, to answer sooner ----

    def guess(self, words: str) -> None:
        """They may have finished with these words: have the notes made while we wait to be sure. The answer is used only if
        nothing in the question has changed by then, so at worst it was made for nothing."""
        words = words.strip().replace("’", "'")
        if not words or self.guesses >= 2 or self.switch.leaning or self.outcome != "in progress":
            return
        spoke = language_of(words, self.switch.now, self.place.lang) or self.place.lang
        words = in_digits(words, spoke) if spoke in TONGUES else words
        words = self._made_plain(words)[0]
        if _early(ask := self._form(words, [*self.history, dict(who="them", text=words)])) not in self.early:
            self.guesses += 1
            self._soon(ask, self.client.chat)

    def _made_plain(self, words: str) -> tuple[str, set[int], dict[int, int]]:
        """"8 कर दो" is 8000, and "24000 for all three" is 8000 for one. Also the amounts that could be either, and what was divided."""
        b, near = self.brief, self.so_far or self.amount or self.offer or self.brief.budget
        if not b.ask_price:
            return words, set(), {}
        if b.count:
            words = group.mark(words, b.count)
        words = self._in_full_but_hours(words, near) if b.per == "month" else words       # "come by 9:45, gate shuts 10 baje": the 10 is an hour
        if not b.count:
            return words, set(), {}
        known, move = None if self.whose else self.facts.price and self.amount, self._open_line()["move"]
        if self.whose and move == "for_one" and (answer := group.answered(words, b.count, self.facts.price)):
            known = group.each(self.facts.price, b.count) if answer == "all" else self.facts.price
        return group.for_one(words, b.count, known, move == "for_one" or move == "price" and self.place.lang in group.EACH)

    def _in_full_but_hours(self, words: str, near: int | None) -> str:
        """Short amounts filled out, except a number that is itself a clock time: "9:45", "10 baje", "7 pm"."""
        full = self._in_full(words, near)
        if full == words or CLOCK.findall(words) == CLOCK.findall(full):
            return full
        out, at = [], 0
        for m in CLOCK.finditer(words):
            out += [self._in_full(words[at:m.start()], near), m.group()]
            at = m.end()
        return "".join(out + [self._in_full(words[at:], near)])

    def _in_full(self, words: str, near: int | None) -> str:
        """The number of people is never short for thousands: "for all three" stays that."""
        if not self.brief.count:
            return in_full(words, near)
        kept: list[str] = []
        hidden = group.count_words(self.brief.count).sub(lambda m: kept.append(m[0]) or f" \ue000{chr(0xe001 + len(kept) - 1)} ", words)
        out = in_full(hidden, near)
        return words if out == hidden else re.sub(" \ue000(.) ", lambda m: kept[ord(m[1]) - 0xe001], out)

    def _soon(self, ask: dict, send) -> None:
        if (key := _early(ask)) not in self.early:
            task = self.early[key] = asyncio.ensure_future(send(**ask))
            self.unused.add(task)
            task.add_done_callback(lambda done: (self.unused.discard(done), done.cancelled() or done.exception()))

    async def _ask(self, ask: dict, send):
        """The answer that is already on its way, or a new one."""
        if task := self.early.pop(_early(ask), None):
            try:
                return await task
            except (RuntimeError, ConnectionError, OSError):
                pass                            # it is asked again as if nothing had been
        return await send(**ask)

    async def settle(self) -> None:
        """At the end of the call: what is still on its way is paid for, so it has to be counted."""
        if self.unused:
            await asyncio.wait(self.unused, timeout=5)

    async def _which_language(self, words: str) -> str | None:
        """"Irukku, maasam 9000": the transcription writes a language in English letters until it has heard a longer sentence in it."""
        try:
            got = (await self.client.decide({"they said": words}, {
                "language": {"type": "choice", "instructions": "This was said on the phone in India and written down in English letters. Which language is it?", "criteria": {g: name for g, name in LANGUAGES.items()}}}))["language"]["probabilities"]
        except (KeyError, RuntimeError):
            return None
        best = max(got, key=got.get)
        return best if got[best] > 0.75 else None

    async def speak_in(self, lang: str) -> None:
        """From the next line on. If the user's own words cannot be put into that language, we go on in the one we had."""
        try:
            self.brief = await self.translate(self.brief, lang)
        except (RuntimeError, ValueError, KeyError) as error:
            print("could not change to", lang, type(error).__name__, flush=True)
            self.switch.now = self.place.lang
            return
        self.place, self.switched = replace(self.place, lang=lang), True
        self.reacted = None, ("", "")
        self._new_forms()

    def _their_words(self) -> str:
        """Their last words, to look for "no", "last price" and the like: in a newer language with the English beside them."""
        return next((h.get("check") or h["text"] for h in reversed(self.history) if h["who"] == "them"), "")

    async def _hear(self, words: str, clip: str | None, timing: list[dict] | None, mixed: bool) -> Say:
        if self.said_bye:
            return Say("", "done", done=True)
        original = words.strip()
        words = original.replace("’", "'")
        if not words:
            if self.asked.get("again", 0) >= MAX_ASKS:
                self.outcome = "could not hear them"
                if self._open_line()["move"] == "confirm":
                    self.board.withdraw(self.place.id)
                return self._say("bye_none", done=True)
            return self._say("again")
        if mixed:
            return await self._unclear(words, clip, timing)
        self.unclear = 0
        spoke = language_of(words, self.switch.now, self.place.lang) or self.place.lang
        words = in_digits(words, spoke) if spoke in TONGUES else words
        self.guesses = 0
        before, was, known = self._open_line(), self.so_far, dict.fromkeys(self._charge_keys(), 0) | self._charge_keys()
        self.history.append(dict(who="them", text=words, clip=clip, words=timing or []))
        self.place_turns += 1
        self.estimated = set()
        words, either, wholes = self._made_plain(words)
        for_all = bool(wholes)
        if for_all:
            self.history[-1]["check"] = words
        new_numbers = numbers(words) - self.heard_numbers - numbers(before["text"])
        self.earlier = set(self.heard_numbers)
        self.heard_numbers |= numbers(words)
        if self.price_is_clear:
            self._soon(self._mood_question(before["line"], words), self.client.decide)       # asked now, used only if the price is still the same afterwards
        heard = await self._listen(words)
        if self.brief.find_out:
            return self._find_out(heard, original)
        if for_all and self.place.lang != "en-IN":
            heard["english"] = await self._in_english(self.history[-1]["text"])      # the caption is what they said, with their amount
        if before["move"] in OFFERS and (ours := {self.last_amount, self.offer} - {None, 0}) and isinstance(heard.get("other_charges"), list) \
                and (TOO_LOW.search(words) or TOO_LOW.search(heard["english"] or "")) and not (NAMES_CHARGE.search(original) or NAMES_CHARGE.search(heard["english"] or "")):
            mentions = number_mentions(words)
            comments = {amount for amount in ours if mentions.count(amount) == 1}
            heard["other_charges"] = [x for x in heard["other_charges"] if not (isinstance(x, dict) and x.get("amount") in comments)] or None
        english = heard["english"] or ""
        if heard["price"] and is_time_amount(heard["price"], words, english):
            heard["price"] = None               # a time of day is never a price
        if heard["total"] and is_time_amount(heard["total"], words, english):
            heard["total"] = None
        if heard.get("other_charges"):
            kept = [x for x in heard["other_charges"] if not (isinstance(x, dict) and isinstance(x.get("amount"), int) and is_time_amount(x["amount"], words, english))]
            if len(kept) != len(heard["other_charges"]):
                heard["other_charges"] = kept or None
        if heard["price"] and heard["price"] != self.amount and heard["price"] in {int(n.replace(",", "")) for m in WHY_OF.finditer(words) for n in m.groups() if n}:
            if number_mentions(words).count(heard["price"]) == 1:
                heard["price"] = None           # "why 12000?" alone does not name their price
        if self.brief.per == "month" and heard["price"] and heard["price"] not in numbers(words) and heard["price"] in numbers(short := self._in_full(words, heard["price"])):
            words = short                       # their first price: "आठ" was noted as 8000
        only_words = False
        if (spoke in TONGUES or in_english_letters(words)) and is_english(heard["english"]):       # our lists of words are Hindi, Telugu and English: look in the translation too
            only_words = not self._amounts(words) and bool(self._amounts(heard["english"]))         # an amount we know from the translation alone
            gloss = heard["english"] if not numbers(words) else re.sub(r"\d[\d,]*(?:\.\d+)?", lambda m: m[0] if numbers(m[0]) <= said(words) else " ", heard["english"])
            words = self.history[-1]["check"] = f"{words} . {gloss}"
            new_numbers |= numbers(words) - self.heard_numbers - numbers(before["text"])
            self.heard_numbers |= numbers(words)
        if before["move"] in OFFERS and self.last_amount and not heard["price"] and not heard["total"] and OKAY_THEN.match(words) and not numbers(words) \
                and not (DENIES.search(NO_PROBLEM.sub("", words)) or TOO_LOW.search(words) or NOT_YET.search(words) or NOT_YET.search(heard["english"] or "") or CONTACT.search(words) and heard["wants_no_calls"]):
            heard["agreed_to_our_amount"] = True         # "okay, but which company is it?" is a yes. It is read back before it counts
        wants_offer = self._asks_budget(words, heard)
        if heard["asked_us_something"] and (wants_offer or MORE.search(words)):
            heard |= dict(asked_us_something=False, our_answer=None, our_answer_in_english=None)
        if heard["asked_us_something"] and not (heard["our_answer"] or "").strip() and not CONTACT.search(words):
            heard |= await self._look_up(words)
        heard |= await self._sure_they_ask(heard, words)
        if heard["asked_us_something"] and not self._asked_what_we_are(heard, words) and not await self._answer_holds(heard, words):
            self.dropped.append(f"our_answer={heard['our_answer']}")
            heard |= dict(our_answer=None) | await self._look_up(words)
            if not await self._answer_holds(heard, words):
                heard |= dict(our_answer=None)
        if self.place.lang != "en-IN" or FOREIGN.search(words):
            if not is_english(heard["english"]):                # left out, or the whole form came back broken
                heard["english"] = await self._in_english(words)
            self.history[-1] |= dict(en=heard["english"]) if heard["english"] else dict(untranslated=True)
        self.heard_us = _content(words) != set() and not _is_question(words) and not (self.brief.for_today and OTHER_DAY.search(words))
        words = self._charges_for_one(heard, words, either)
        whose = None
        if self.whose and before["move"] == "for_one":
            whose = next((a for t in (self.history[-1]["text"], heard["english"] or "") if (a := group.answered(t, self.brief.count, self.facts.price))), None)
            if whose == "all":                  # said in a newer language: only the translation told us
                words = group.for_one(words, self.brief.count, group.each(self.facts.price, self.brief.count))[0]
                heard |= {k: None for k in ("price", "total") if heard[k] == self.facts.price}
        elif self.brief.count and self.brief.ask_price and not for_all and is_english(heard["english"]) and self.place.lang != "en-IN":       # what our lists of words missed may be plain in the translation
            theirs = None if self.whose else self.facts.price and self.amount
            _, unsure, divided = group.for_one(heard["english"], self.brief.count, theirs, before["move"] == "price" and self.place.lang in group.EACH)
            either = either | unsure | set(divided.values())
        said_before, asked_for = changed.told(self.facts, self.brief), self.so_far
        deal, terms_before = self._deal(), self.terms
        earlier_deal = replace(self.facts, covers={k: replace(c) for k, c in self.facts.covers.items()}) if asked_for else None
        self._note(heard, words, whose, either, wholes)
        if (resolved := self._which_is_right(before["move"], said_before, words, heard)):
            said_before.pop(resolved, None)
        price_changed = self._deal() != deal
        self._notice_a_raise(before["moves"], known)
        if self.raise_to and earlier_deal and asked_for == self.facts.raised_from:
            self.earlier_deal = earlier_deal
        self._notice_a_change(before["move"], said_before, asked_for)
        self._notice_same_turn_clash(heard, self.history[-1]["text"], heard.get("english") or "")
        self.learned |= changed.told(self.facts, self.brief) != said_before or self.muddled or self.whose
        self.news |= price_changed or self.terms != terms_before or before["move"] == "confirm" or self.facts.available is False or TAKES_BACK.search(words) is not None

        mood, hesitates, not_yes = None, False, False
        if price_changed:
            self.board.withdraw(self.place.id)       # the old price is gone. The new one goes up below, once we know how sure they are
        if self.facts.available is False or not self.price_is_clear:
            self.board.withdraw(self.place.id)
        elif self.price_is_clear:
            mood = await self._price_mood(before["line"], words)
            if price_changed or before["move"] == "confirm":
                # an amount in words, or a range, is not a price we can rely on yet
                plain = self._without_parts(words, before)
                big_drop = bool(was and self.so_far and self.so_far < was * 0.5 and (not self.last_amount or self.so_far < self.last_amount * 0.8))
                unsure = self.switched or only_words or has_spelled_amount(words) or is_range(words) or self.guessed_all_in or trust.STARTING.search(plain) or trust.WORD_RANGE.search(words) or not all_clear(self.standing) or bool(self.raise_to) or bool(NOT_SURE_YET.search(words) or HEDGES.search(words)) or big_drop
                if before["move"] == "confirm":              # "yes, and 40 for delivery": an amount the notes did not place anywhere
                    unsure = unsure or any(n >= 10 for n in new_numbers - self._placed())
                    hesitates = before.get("in_parts") and self._hesitates(words, heard["english"] or "")       # "maybe 8800", after "8800 plus 1500 for food"
                    not_yes = bool(trust.not_a_yes(words))
                    unsure = unsure or hesitates or not_yes
                if before["move"] != "confirm":
                    unsure = unsure or heard.get("unsure") or _is_question(words) or self._doubtful_offer(words, heard["english"])
                offered = (not unsure and mood == "refused" and before["move"] in MOVES
                           and self.amount in numbers(original) and self.amount != self.last_amount
                           and bool(COUNTER_OFFER.search(words) or LAST_WORD.search(words)))
                self._post_quote(words, mood == "firm" and not unsure, clip, before["line"], offered)
            elif mood in ("vague", "withdrawn") or self._doubtful_offer(words, heard["english"]):
                self.board.withdraw(self.place.id)
        if self.price_is_clear and (latest := self.board.latest(self.place.id)):
            latest.separate, latest.open = self._not_in_it()         # "electricity is separate" may come after the price

        self.truth = self._who_we_are(heard, words)
        # "yes, fixed, I have other calls", "7200, now let me work" and "fine, leave it" after we said so are not requests never to call
        settled = before["move"] == "confirm" and mood == "firm" and not not_yes or bool(heard["price"] or heard["total"]) and bool(numbers(words)) or MORE.search(words) is not None or before["move"] in HAGGLE and (numbers(words) or before["move"].startswith("walk"))
        if heard["wants_no_calls"] and (not (price_changed or settled) or STOP.search(words)):       # "8200, and not a word more!" is bargaining
            self.board.withdraw(self.place.id)
            self.outcome = NO_AI if heard["refuses_ai"] else "asked us to stop"
            return self._say("bye_stop", done=True)
        if heard["refuses_ai"]:
            self.board.withdraw(self.place.id)
            if self.asked.get("ai_reason") and await self._really_refuses(words):
                self.outcome = NO_AI
                self.truth = "", ""             # they have just heard it
                return self._say("bye_ai", done=True)
            if not self.asked.get("ai_reason"):
                return self._say("ai_reason")      # one honest try, then we leave them alone
        if before["move"] in HAGGLE:
            self.refused = 0 if was and self.so_far and self.so_far < was or before["move"] == "group" else self.refused + 1
        if before["move"].partition(":")[0] in ("include", "ease", "waive") and (SAYS_YES.search(words) or CAN_DO.search(words)) and not DENIES.search(NO_PROBLEM.sub("", words)):
            self.stopped_haggling = True         # they gave us something: that is the end of it
            if before["move"] == "include":
                self.facts.usual[sweetener(self.brief).label] = "included"
                self._remember(2 * self.heard_turns - 1)
        final = any(LAST_WORD.search(t) for t in (words, heard["english"] or ""))
        if before["move"] in HAGGLE and before["move"] != "confirm":
            again = was and self.so_far == was and bool({self.amount, self.so_far, self.facts.price} & (numbers(words) - {self.last_amount}))      # the same price once more
            if again and before["move"] != "group" or final or any(BUSY.search(t) for t in (words, heard["english"] or "")):
                self.last_words += 1
            if self.last_amount and self.price_is_clear and (self.last_amount in (self.amount, self.so_far) and price_changed or heard["agreed_to_our_amount"] and self.last_amount in (self.facts.price, self.amount, self.so_far)):
                self.stopped_haggling = True     # they said yes to the amount we named
                self.accepted_offer = True
        elif final and self.price_is_clear and before["move"] != "confirm":
            self.last_words += 1
        self.annoyed = before["move"] == "counter" and (ANNOYED.search(words) is not None or TOO_LOW.search(words) is not None and self.so_far == was)
        self.asked_our_offer = wants_offer
        prefix = self._reply(heard)
        if wants_offer and self.brief.ask_price and self.facts.price is None:
            self.asked["you_first"] = self.asked.get("you_first", 0) + 1
            if self.asked["you_first"] == 1:
                prefix = self._both(prefix, self._fixed("you_first"))
        self.reaction = not any(prefix)
        if self.reaction:
            prefix = self._react(before["move"], was)
        if before["move"] == "confirm" and self.confirmed and self.terms != self.confirmed and self.terms[:2] == self.confirmed[:2] and not numbers(words) \
                and [c for c in self.terms[2] if not c.power] == [c for c in self.confirmed[2] if _key(c.name) and not c.power]:
            self.confirmed = self.terms          # "yes, nothing except the current bill": now that charge has a name, and nothing else moved
        if self._would_agree():
            await self._check_price()
        else:       # "before that, where are you calling from?": or "the deposit is 8500": the price still needs its yes
            denied_same_total = (
                before["move"] == "confirm" and not price_changed and self.asked.get("confirm", 0) == 1
                and self.total is not None and self.total in numbers(words)
                and not (numbers(trust.strip_times(words)) - non_rent_numbers(words) - {self.total, self.amount, self.facts.price, *self._known_charge_amounts()})
            )
            if denied_same_total:
                self.reconfirm_total = self.total
            self.read_back_unanswered = before["move"] == "confirm" and not price_changed and bool(denied_same_total or hesitates or not_yes or heard["asked_us_something"] or heard["asks_who_is_calling"] or heard["asks_about_recording"] or _is_question(words) or mood == "unrelated" and not self._asked_what_we_are(heard, words))
        return self._next(prefix)

    def _find_out(self, heard: dict, words: str) -> Say:
        """Keep the reply itself. The notes identify the question, never supply a fee."""
        f = self.facts
        if self.place.lang != "en-IN" and heard["english"]:
            self.history[-1]["en"] = heard["english"]
        if heard["wants_no_calls"] or heard["refuses_ai"] or STOP.search(words):
            self.outcome = NO_AI if heard["refuses_ai"] else "asked us to stop"
            return self._say("bye_ai" if heard["refuses_ai"] and not heard["wants_no_calls"] and not STOP.search(words) else "bye_stop", done=True)
        move = self._open_line()["move"]
        if move in ("open", "open_practice", "available"):
            self._note_available(heard, words)
        from .inquiry import names_fee, reading, split_reply

        english = heard["english"] or ""
        prefix = self._who_we_are(heard, words)
        replies = {}
        for i, q in enumerate(self.brief.questions, 1):
            answer = heard[f"answer_{i}"]
            if not isinstance(answer, str) or not answer.strip() or not self.asked.get(f"ask:{q.label}"):
                continue
            # The model can repeat an old answer from "Known so far".
            # A correction needs evidence in this turn.
            if q.label in f.answers and move != "ask:" + q.label:
                if q.kind == "amount":
                    _, noted = reading(q.label, answer)
                    if not noted or not names_fee(q.label, words, english):
                        continue
                    if noted[0] not in numbers(words) and reading(q.label, words)[1] != noted:
                        continue
                elif answer.casefold() not in (words + " " + english).casefold():
                    continue
            if not asked_back.is_theirs(answer, words, english):
                replies[q.label] = answer
        if move.startswith("ask:") and move[4:] not in replies and (any(prefix) or heard["asked_us_something"]
                or asked_back.only_asks(words) or asked_back.only_asks(english)):
            self.asked_back.add(move)
            return self._go_on(prefix)
        for label, answer in replies.items():
            text, gloss = split_reply(answer, words, english) if len(replies) > 1 else (words, english)
            old = f.answers.get(label)
            if old and answer.strip(" .").lower() in ("yes", "correct", "right", "same"):
                continue
            state, value = reading(label, text, gloss)
            key = "reply:" + label
            if old and "unclear:" + label not in f.moments:
                before, previous = reading(label, old, f.moments.get(key, {}).get("english", ""))
                if before == "answered":
                    if state != "answered" or not isinstance(value, tuple) or value[0] == previous[0]:
                        continue
                    change = next((c for c in f.changed if c["what"] == label), None)
                    if not change:
                        change = dict(what=label, before=old, before_english=f.moments.get(key, {}).get("english", ""), r_before=None, r_after=None)
                        f.changed.append(change)
                    change["after"] = text
                    change["after_english"] = gloss
            f.answers[label] = text
            f.moments[key] = dict(n=2 * self.heard_turns - 1, english=gloss)
            f.moments.pop("unclear:" + label, None)
        if move.startswith("ask:") and move[4:] not in f.answers:
            # Keep the words even when the notes missed the answer.
            label = move[4:]
            f.answers[label] = words
            if names_fee(label, words, "", known=False) and reading(label, words, english)[0] == "answered":
                f.moments["reply:" + label] = dict(n=2 * self.heard_turns - 1, english=english)      # they named the fee and its amount
            else:
                f.moments["unclear:" + label] = dict(n=2 * self.heard_turns - 1)
        return self._go_on(prefix)

    def _asks_budget(self, words: str, heard: dict) -> bool:
        """"What is your budget?", in their words or in the translation."""
        english = heard["english"] if is_english(heard["english"]) else ""
        return any(ASKS_OFFER.search(t) or BUDGET.search(t) and _is_question(t) for t in (words, english) if t)

    async def _unclear(self, words: str, clip: str | None, timing: list[dict] | None) -> Say:
        """They spoke while we were speaking, or our own voice came back with theirs. Nothing in it is written down: it can
        never name, change or agree to a price. Only a clear stop, a no, and a question about who is calling count."""
        before = self._open_line()
        self.history.append(dict(who="them", text=words, clip=clip, words=timing or [], unclear=True))
        self.place_turns += 1
        self.unclear += 1
        theirs = " ".join(not_ours(words, before["text"]))
        asked = any(x.search(theirs) or x.search(words) and not x.search(before["text"]) for x in (ASKS_WHO, ASKS_RECORDED))
        self.truth = self._fixed("am_ai") if asked else ("", "")
        if STOP.search(words) and not STOP.search(before["text"]):
            self.outcome = "asked us to stop"
            return self._say("bye_stop", done=True)
        self.no_more |= CLEAR_NO.search(theirs) is not None
        if self.unclear > MAX_UNCLEAR:
            self.outcome = "could not hear them"
            if before["move"] == "confirm":
                self.board.withdraw(self.place.id)
            return self._say("bye_none", done=True)
        if before["move"] == "confirm":     # a yes to "once more?" must be a yes to the price
            times = self.asked["confirm"]
            say = self._read_back(self._fixed("again"))
            self.asked["confirm"] = times
            return say
        return self._say("again")

    async def _listen(self, words: str) -> dict:
        ask = self._form(words, self.history)
        for temperature in (0, 0.3):
            raw = await self._ask(ask | dict(temperature=temperature), self.client.chat)
            try:
                heard = json.loads(raw)
                return {k: heard.get(k) for k in self.schema["required"]}
            except (json.JSONDecodeError, AttributeError):
                continue
        return dict.fromkeys(self.schema["required"])

    def _form(self, words: str, history: list[dict]) -> dict:
        """What the model is asked about their words. `history` ends with them."""
        known = {k: v for k, v in asdict(self.facts).items() if v not in (None, {}) and k not in ("moments", "changed", "whole", "whose", "muddled", "folded")}
        known["covers"] = {i.label: self.facts.covers[i.id].state for i in self.brief.must_include if self.facts.covers[i.id].state}
        state = {
            "the user": self.brief.told,
            "Known so far": known,
            "Earlier": [f"{h['who']}: {h['text']}" for h in history[-6:-2]],
            "Assistant's last line": self._open_line()["text"],
            "Their latest words": words.rstrip(" .।"),        # a full stop comes only with the final transcript
        }
        messages = [dict(role="system", content=self.prompt), dict(role="user", content=json.dumps(state, ensure_ascii=False))]
        return dict(messages=messages, schema=self.schema, temperature=0, max_tokens=600)

    async def _in_english(self, words: str) -> str | None:
        """Only the caption, when the notes came without one."""
        schema = {"type": "object", "properties": {"english": {"type": "string"}}, "required": ["english"], "additionalProperties": False}
        try:
            got = json.loads(await self.client.chat([dict(role="user", content=f"Someone in India said this on the phone, about a {self.brief.place_type}:\n{words}\nenglish: a full, exact translation into English, with amounts in digits.")],
                                                    schema=schema, temperature=0, max_tokens=250))["english"].strip()
        except (json.JSONDecodeError, KeyError, AttributeError, TypeError, RuntimeError):
            return None
        return got if is_english(got) and numbers(got) <= said(words) | numbers(words) else None

    async def _look_up(self, words: str) -> dict:
        """They asked something and the notes left the answer empty: look once more, at nothing but the question and the facts."""
        schema = {"type": "object", "properties": {"our_answer": _null("string"), "our_answer_in_english": _null("string")}, "required": ["our_answer", "our_answer_in_english"], "additionalProperties": False}
        ask = (f"On a phone call someone asked about the customer: {words}\nWhat we may tell them: {self.brief.told}\n"
               f"our_answer: one polite spoken sentence of at most 8 words in {LANGUAGES[self.place.lang]} with only the one fact that answers them. Leave the person out, like 'from 5 January' or 'a student': no name, no 'they', no 'I'. null if none of it does. "
               "Never add anything. Write every number and date in digits, like 5 January. our_answer_in_english: exactly the same in English.")
        try:
            got = json.loads(await self.client.chat([dict(role="user", content=ask)], schema=schema, temperature=0, max_tokens=200))
            return {k: got.get(k) for k in schema["required"]}
        except (json.JSONDecodeError, AttributeError):
            return {}

    async def _sure_they_ask(self, heard: dict, words: str) -> dict:
        """The notes say they asked who is calling, but nothing in their words does: check, so that nobody hears the same line after every sentence."""
        flags = dict(asks_who_is_calling=False, asks_about_recording=False)
        suspected = heard["asks_who_is_calling"] or heard["asks_about_recording"] or heard["asked_us_something"] and IDENTITY.search(heard["our_answer"] or "")
        if self._just_told() and not self._asks_again(words):
            return flags
        if not suspected or self._asked_what_we_are(flags, words):
            return {}
        if self._just_told() and (heard["price"] or heard["total"]) and numbers(words):
            return flags                        # "AI? Strange. Look, 9900": they heard it, and went on
        try:
            got = await self.client.decide({"the caller said": self._open_line()["text"], "they said": words}, {
                "who": {"type": "choice", "instructions": "In what they said, do they ask who or what is calling them, or whether the call is recorded?",
                        "criteria": {"asks": "They ask who is speaking, if it is a person or a machine, where the call is from, or if it is recorded",
                                     "other": "They ask something else, such as about the job or the customer, or ask nothing"}}})
            just_said = self._just_told()
            asks = got["who"]["probabilities"]["asks"] > (0.8 if just_said else 0.3)         # when in doubt, say it, but not twice in a row
        except (KeyError, RuntimeError):
            asks = True
        return dict(asks_who_is_calling=True) if asks else flags

    async def _really_refuses(self, words: str) -> bool:
        """"Is Rahul a real person, or a robot like you?" is a joke, not a no. Asked before we hang up on them for it."""
        try:
            got = await self.client.decide({"the caller, an AI, said": self._open_line()["text"], "they said": words}, {
                "refuses": {"type": "choice", "instructions": "Will they go on talking with this AI caller?",
                            "criteria": {"refuses": "They will not talk to an AI: they ask for a person instead, or say the customer should call",
                                         "goes_on": "They answer, ask something, joke or wonder about it, and go on talking"}}})
            return got["refuses"]["probabilities"]["refuses"] > 0.4
        except (KeyError, RuntimeError):
            return True

    async def _answer_holds(self, heard: dict, words: str) -> bool:
        """Every sentence, in their language and in English, has to be in the facts by itself, and one has to answer them."""
        spoken, english = sentences(heard["our_answer"] or ""), sentences(heard["our_answer_in_english"] or "")
        if IDENTITY.search(heard["our_answer"] or ""):
            return False
        if (ans := (heard["our_answer"] or "").strip()) and not right_language(ans, self.place.lang, self._allowed_words()):
            return False
        stems = lambda text: {w[:3] for w in _content(text)}
        if stems(heard["our_answer_in_english"] or "") & stems(f"{words} {heard['english'] or ''}") - stems(self.brief.told):
            return False                        # "single or sharing?" is not answered with "single or sharing"
        parts = [" / ".join(dict.fromkeys(pair)) for pair in zip(spoken, english)] if len(spoken) == len(english) else [*spoken, *english]
        checks = [await self._is_told(words, part) for part in parts]
        return all(told for told, _ in checks) and (not checks or any(fits for _, fits in checks))

    async def _is_told(self, words: str, answer: str) -> tuple[bool, bool]:
        """Is that sentence really in what the user told us, and does it answer them? The model likes to be helpful: asked when the cloth will come, it once named a day."""
        got = await self.client.decide({"facts": self.brief.told, "they asked": words, "answer": answer}, {
            "answer": {"type": "choice", "instructions": "Is everything in the answer taken from the facts?",
                       "criteria": {"stated": "The facts plainly say this", "guessed": "The facts do not say this, or say something else"}},
            "part": {"type": "choice", "instructions": "Look at each claim in the answer on its own: who does what, when, where.",
                     "criteria": {"all_in": "Every claim is in the facts", "extra": "At least one claim, promise or action is not in the facts"}},
            "fits": {"type": "choice", "instructions": "They asked for one piece of information. Does the answer give it?",
                     "criteria": {"gives_it": "The answer gives the very thing they asked for",
                                  "other": "The answer is about something else, only repeats their question, or gives other details about the job"}}})
        return got["answer"]["probabilities"]["stated"] > 0.6 and got["part"]["probabilities"]["all_in"] > 0.55, got["fits"]["probabilities"]["gives_it"] > 0.5

    def _supported(self, value: int | None, words: str, base: int | None = None) -> bool:
        """Did they really say this amount (or a cut from a known one)?"""
        if value is None or value <= 0:
            return False
        if value in numbers(f"{self.brief.want} {self.brief.area}") and not is_price_of(value, words):
            return False                        # "yes, 1500 watt" is not a price
        heard = numbers(words)
        return value in heard or (base is not None and base - value in heard) or (not heard and has_spelled_amount(words))

    def _note_available(self, heard: dict, words: str) -> None:
        f, move = self.facts, self._open_line()["move"]
        asked = move in ("open", "open_practice", "available", "ai_reason")
        other_day = self.brief.for_today and OTHER_DAY.search(words) is not None
        self.said_other_day |= other_day
        offer = heard["price"] or heard["total"]
        if heard["available"] == "no" and asked and heard["main_job"] != "no" and not other_day and CAN_DO.search(words) and not (DENIES.search(words) or CANNOT.search(words) or GONE.search(words)):
            heard["available"] = "yes"          # "we can, today after 3" is a yes
        if heard["available"] == "no" and move in HAGGLE and offer in numbers(words) and not other_day:
            pass                                # "7700, and let's finish this" is an offer, not the end of the room
        elif heard["available"] == "no" and heard["main_job"] != "no" and not other_day and self._lacks_an_item(heard, words) and (heard["main_job"] or not self.asked.get("available")):
            f.available = True if heard["main_job"] else None      # "we can come, but we don't do gas refills": noted, and we go on. If it is not clear, ask once
        elif heard["available"] == "no":
            haggling = move in HAGGLE         # "can't do that" is about the price here
            if asked or f.available is None or GONE.search(words) or CANNOT_COME.search(words) and not (haggling and TOO_LOW.search(words)) or other_day:       # "nobody can come for so little" is about the price
                f.available = False
            elif CANNOT.search(words) and (not haggling or self.brief.for_today and TODAY.search(words)) and self.asked.get("available", 0) < MAX_ASKS:
                f.available = None              # not sure what they cannot do: ask again
        elif heard["available"] == "yes" and other_day and not TODAY.search(words):
            f.available = None if self.asked.get("available", 0) < MAX_ASKS else False   # "yes, tomorrow": ask again
        elif heard["available"] == "yes" and (f.available is None or asked):
            f.available = True
        elif heard["available"] is None and asked and f.available is None and heard["main_job"] != "no" and not other_day and CAN_DO.search(words) and not DENIES.search(words):
            f.available = True                  # the notes missed a plain "we can do it"
        if f.available is False and heard["instead"] and numbers(heard["instead"]) <= said(words):
            f.instead = heard["instead"]

    def _lacks_an_item(self, heard: dict, words: str) -> bool:
        """Is their "no" about something the price has to cover, and not about coming or about today?"""
        if CANNOT_COME.search(words) or NOT_TODAY.search(words):
            return False
        return any(heard[f"item_{i}"] == "none" or talks_of(x, words) for i, x in enumerate(self.brief.must_include, 1))

    def _deal(self) -> tuple:
        return self.so_far, self.amount, self.covers, self.price_is_clear, all_clear(self.standing)

    def _amounts(self, words: str) -> set[int]:
        """Numbers in their words that could be about the price."""
        size = self.amount or 0
        return {n for n in numbers(NOT_MONEY.sub(" ", words)) - numbers(f"{self.brief.want} {self.brief.area} {self.brief.about}") - percents(words) if max(20, size * 0.015 / (self.brief.count or 1)) <= n <= max(size, 1000) * 20}

    def _unexplained(self, heard: dict, words: str, old: tuple) -> bool:
        """Did they say an amount that is in none of the things we noted? Then the total is not known."""
        words = OTHERWISE.sub(" ", words)
        if self._one_too_many(heard, words, old[1]):
            return True
        amounts, line = self._amounts(words), self._open_line()
        amounts -= non_rent_numbers(words, self.brief.per) | self._deposit_sums(words, heard["price"])
        if line["move"] in HAGGLE and self.last_amount and self.facts.price in amounts and self.facts.price != old[1]:
            amounts -= {self.last_amount}       # "for 5500 you get tea and snacks. Give 9000"
        if self._everything(words) and not amounts and self.extra and line["move"] in HAGGLE and not (KEEPS.search(words) or DENIES.search(words) or CANNOT.search(words)):
            return self._charge_keys() == {k: v for k, v in self._charge_keys().items() if v}       # "all included", with a charge still standing
        if {heard["price"], heard["total"]} & amounts - self._placed():
            return True                         # noted as the price, and yet it is not
        small = {n for p in self._parts(NO_EXTRA.sub(" ", words)) if ON_TOP.search(p) and re.search(UNITS["day"], p, re.I) and not WAITS.search(p) and not MAYBE.search(p) for n in numbers(p) if n >= 20}
        if small - self._placed() and not DEPOSIT.search(words):
            return True                         # "and 50 a day for laundry, extra", and nobody noted it
        if not amounts or DEPOSIT.search(words) or line["move"].startswith(("ask:", "changed:answer:")) and not ON_TOP.search(words) or is_range(words):
            return False
        if self.so_far in amounts and sum(amounts - {self.so_far}) == self.so_far:
            return False                        # "2200 and 300, so 2500"
        told = self._in_answers(heard) & numbers(words)         # "100 extra on Sunday": they answered our question
        if self.facts.price != old[1] and self.so_far == self.facts.price and any(ON_TOP.search(p) and not BY_USE.search(p) and not self._of_a_meter(p) and not WAITS.search(p) and not (told and MAYBE.search(p)) and not numbers(p) & {c.amount for c in self.standing if c.amount and (not c.settled or c in self.separate)} for p in CLAUSES.split(words) if p) and not DENIES.search(words) and not self._everything(words):
            return True                         # "2200, the visit is separate", noted as if there was nothing beside it
        left = amounts - self._placed()
        if line["move"] != "went_up":           # "5600? No way" is about ours. "Who is this? 5600" is theirs
            no, asked = DENIES.search(words) or TOO_LOW.search(words), set().union(*map(numbers, re.findall(r"[^.?!।]*\?", words)))
            left -= numbers(line["text"]) & (left if no else asked)
        if {self.facts.price, self.amount, self.so_far} & amounts and not ON_TOP.search(words):
            left -= {n for n in self.earlier if n >= (self.amount or 0) / 2}        # "I said 9000, now 8500"
        added_up = self.so_far if self.so_far != self.facts.price else None          # "9700 plus 700", when 9000 and 700 also make 9700
        return bool(left) or added_up in amounts and self.facts.price not in amounts and self._comes_before(added_up, {c.amount for c in self.facts.charges or ()} | {c.cost for c in self.facts.covers.values()}, words) and len(amounts) > 1

    def _everything(self, words: str) -> re.Match | None:
        """"All included". The "all" of "for all three" is the people."""
        words = group.without_marks(words, self.brief.count) if self.brief.count else words
        return EVERYTHING.search(ALL_OF_ONE.sub(" ", ALL_BUT_NOT_IT.sub(" ", words) if numbers(words) else words))

    def _parts(self, words: str) -> list[str]:
        return [p for clause in CLAUSES.split(words) if clause for p in group.JOINS.split(clause) if p.strip()]

    def _all_in_it(self, words: str) -> bool:
        """Do they plainly say that nothing comes on top of this amount? "Food included" is about the food, and "lift extra" says that something does."""
        named = lambda p: any(talks_of(x, p) for x in (*self.brief.must_include, *self.usual)) or any(set(_key(c.name)) & set(re.findall(r"[^\W\d_]+", p.lower())) for c in self.standing)
        parts = self._parts(NO_EXTRA.sub(" ", words))
        return not any(ON_TOP.search(p) and (self._amounts(p) or not BY_USE.search(p)) for p in parts) and INCLUDED.search(words) is not None and (self._everything(words) is not None or any(INCLUDED.search(p) and not named(p) and not DENIES.search(p) and not _content(INCLUDED.sub(" ", re.sub(r"\d[\d,.]*", " ", p))) for p in parts))

    def _said_apart(self, words: str) -> set[int]:
        """Amounts they plainly put beside the price: "lift 2900 extra"."""
        return {n for p in self._parts(words) if ON_TOP.search(p) for n in self._amounts(p)}

    def _one_too_many(self, heard: dict, words: str, was: int | None) -> bool:
        """"6900, and 6900 pipe": the same number said again for something beside the price, and not noted."""
        f = self.facts
        noted = [c.amount for c in f.charges or ()] + [c.cost for c in f.covers.values()] + [n for a in f.answers.values() for n in numbers(a)]
        for half in {*words.split(" . "), *([heard["english"]] if heard["english"] and not self.brief.count else [])}:
            joined = []
            for part in (p for clause in CLAUSES.split(half) if clause for p in re.split(f"({group.JOINS.pattern})", clause) if p):
                named = {w for w in _content(re.sub(r"\d+", " ", group.FILLER.sub(" ", group.without_marks(part, self.brief.count or 1)))) if w.isalpha() and w not in REPEATS}
                if (JOINED.match(part) or ALSO.search(part)) and named and len(at := [*numbers(part)]) == 1 and not (self._everything(part) or ALL_TOLD.search(part) or LAST_WORD.search(part) or DEPOSIT.search(part)):
                    joined += at
                    same, told = [c for c in f.charges or () if c.amount == at[0]], {k for k, x in UNITS.items() if re.search(x, part, re.I)}
                    if len(same) == 1 and len(told) == 1 and (same[0].per in UNITS and same[0].per not in told or same[0].per == "piece" and told != {"once"}):
                        return True             # "400 a day", and we have it for a month
                    if ALSO.search(part) and at[0] in noted and at[0] not in [x.get("amount") for x in heard["other_charges"] or ()] and not FOREIGN.search(part) and not any(set(_key(c.name)) & named for c in f.charges or () if c.amount == at[0]):
                        return True             # "there is also 2000 for the lift", when the pipe is 2000 as well
            known = {f.price, was, *noted}
            if any(joined.count(a) > noted.count(a) for a in set(joined) & known):
                return True
        return False

    def _charges_for_one(self, heard: dict, words: str, either: set[int]) -> str:
        """A charge said for the whole group is divided like the price. One that could be either has no amount until they say."""
        n, form = self.brief.count, heard["other_charges"] or []
        if not n:
            return words
        if self.brief.per == "piece":           # "600 travel each", once: that is for each of them, like the price
            for x in form:
                x["per"] = "piece" if x.get("per") == "once" else x.get("per")
        costs = [f"item_{i}_cost" for i, _ in enumerate(self.brief.must_include, 1)]
        unclear = ({x.get("amount") for x in form} | {heard[k] for k in costs}) & either - {heard["price"], heard["total"], self.facts.price}
        for amount in unclear:
            one = group.each(amount, n) if amount in group.told_for_all(words, n) else None
            for x in form:
                if x.get("amount") == amount:
                    x |= dict(amount=one) if one else dict(amount=None, per="unclear")
            heard |= {k: one for k in costs if heard[k] == amount}
            if one:
                words = group.divide(words, n, {amount})
        return words

    def _in_answers(self, heard: dict) -> set[int]:
        """Amounts noted as an answer to a question of the user's."""
        return {n for i, _ in enumerate(self.brief.questions, 1) for n in numbers(heard.get(f"answer_{i}") or "") if n >= 20}

    def _named_apart(self, heard: dict, words: str) -> bool:
        """Asked for one total, they gave the price and a charge beside it, and not their sum."""
        amounts, price = self._amounts(words), heard["price"] or heard["total"]
        beside = [x["amount"] for x in heard["other_charges"] or () if x.get("amount") and x["amount"] in numbers(words) and x.get("per") != "percent"]        # also 50 a day
        amounts |= {*beside}
        beside += [n for i, _ in enumerate(self.brief.must_include, 1) if (n := heard[f"item_{i}_cost"]) in amounts and heard[f"item_{i}"] == "extra"]
        beside += [n for n in self._in_answers(heard) & numbers(words) if n not in beside]
        if not beside or price not in amounts or price in beside and not any(x.get("amount") == price and self._by_name(Charge(str(x.get("name") or ""), price), words) for x in heard["other_charges"]) or price + sum(beside) in amounts or price - sum(beside) in amounts - {*beside}:
            return False
        plain = group.without_marks(words, self.brief.count) if self.brief.count else words
        if {*beside} <= self._said_apart(words):
            return amounts == {price, *beside}
        inside = [p for p in self._parts(words) if WITH_IT.search(p) and self._amounts(p) & {*beside}]
        return amounts == {price, *beside} and not (self._everything(words) or ALL_TOLD.search(plain) or inside)

    def _with_the_rest(self, words: str, heard: dict) -> bool:
        """Do they say themselves that this amount is with everything: "all together", "no extra charges", or each thing by its name?"""
        texts = [ALL_OF_ONE.sub(" ", OTHER_ALL.sub(" ", ALL_BUT_NOT_IT.sub(" ", t))) for t in (words, heard["english"] or "")]
        bare = " . ".join(NO_EXTRA.sub(" ", t) for t in texts)
        if ON_TOP.search(bare) or EXCEPT.search(bare):
            return False
        return any(self._everything(t) or ALL_TOLD.search(t) or self._all_in_it(t) or NO_OTHER.search(t) for t in texts) or not self._unnamed(self.facts.folded, self._put_in_it(bare))

    @staticmethod
    def _put_in_it(words: str) -> str:
        """The parts of it that say something is in the price."""
        return " . ".join(p for p in CLAUSES.split(words) if (IS_IN_IT.search(p) or WITH_IT.search(p)) and not DENIES.search(p))

    @staticmethod
    def _unnamed(names: list[str], words: str) -> list[str]:
        """The charges they say nothing about by name."""
        told = {*re.findall(r"[^\W\d_]+", words.lower()), *_key(words)}
        return [n for n in names if not {*_key(n)} & told]

    def _yes_with_all(self, heard: dict, words: str, asked: int) -> bool | None:
        """Their answer to "is that 5500 with everything?". None: another amount, which is a total like any other."""
        if self._amounts(words) - {asked}:
            return None
        texts = [LAST_WORD.sub(" ", NO_PROBLEM.sub(" ", NO_EXTRA.sub(" ", t))) for t in (words, heard["english"] or "")]
        if any(x.search(t) for t in texts for x in (DENIES, ON_TOP, NOT_IN_IT, EXCEPT, APART, BASE_ONLY, HEDGES, NOT_SURE_YET, MAYBE, AS_SAID)) or _is_question(words) or any(x.get("amount") for x in heard["other_charges"] or ()):
            return False
        asked_about, told = self._open_line().get("others") or self.facts.folded, " . ".join([*texts, *(str(x.get("name") or "") for x in heard["other_charges"] or ())])
        some = len(self._unnamed(self.facts.folded, told)) < len(self.facts.folded)
        rest = self._unnamed(asked_about, self._put_in_it(" . ".join(texts)))
        if not self._unnamed(asked_about, told) and not any(re.search(r"\b(?:but|pay|paid)\b|लेकिन|मगर|देना|కానీ|కాని", t, re.I) for t in texts):
            rest = []                           # "yes, parking too"
        if not self._with_the_rest(words, heard) and rest and (some or any(talks_of(x, told) for x in self.brief.must_include)):
            if len(rest) < len(asked_about):    # "yes, with laundry", when parking is open too: that one is settled, and we ask about the other
                self.others, self.bare, self._open_line()["got_on"] = rest, asked, True
                heard["other_charges"] = None
            return False
        if any(THAT_IS_IT.fullmatch(t.strip()) for t in (words, *re.split(r" \. ", words), heard["english"] or "") if t.strip()):
            return True
        return asked in self._amounts(words) or self._with_the_rest(words, heard) or any(SAYS_YES.search(t) or OKAY_THEN.match(t) for t in texts)

    def _note_all_in(self, heard: dict, words: str) -> None:
        """Their answer to "how much is it all together?" is the total, with everything in it."""
        f, amounts, form = self.facts, self._amounts(words), heard["other_charges"] or []
        if (asked := self._open_line().get("is_it_all")) and (yes := self._yes_with_all(heard, words, asked)) is not None:
            self.muddled = not yes              # else we ask how much it is with the rest
            if yes:
                self.asked["all_in"] = 0        # answered: the next price without a word about the rest is a question of its own
            return
        if (BASE_ONLY.search(words) or AS_SAID.search(words)) and not (self._everything(words) or ALL_TOLD.search(words)):       # "rent 7200" is no total: we ask again
            f.price = next((n for n in (heard["price"], heard["total"]) if n in amounts), f.price)
            return
        noted = [x["amount"] for x in form if x.get("amount") in amounts] + [heard[f"item_{i}_cost"] for i, _ in enumerate(self.brief.must_include, 1) if heard[f"item_{i}_cost"] in amounts]
        whole = next((n for n in (heard["total"], heard["price"]) if n in amounts), None)
        everything, on_top = self._everything(words) or ALL_TOLD.search(words), self._said_apart(words)
        food = lambda p: any(talks_of(x, p) for x in self.brief.must_include)
        inside = {n for p in self._parts(words) if WITH_IT.search(p) and not ON_TOP.search(p) and not food(p) for n in self._amounts(p)}       # "9500 with 500 maintenance"
        apart = (on_top if everything else amounts - inside) - {whole} if whole and sum(amounts) != 2 * whole else set()        # named beside the price: it is not in it
        if amounts == {f.price} and not everything and any(WITH_IT.search(p) and food(p) for p in self._parts(words)):
            return                              # "9000 with food" once more: and the rest?
        stands = merged([c for c in f.charges or () if c.amount in apart], heard_charges([x for x in form if x.get("amount") in apart], words, None, heard["english"], self.brief.per == "month")[0])
        if len(amounts) == 1:
            whole = min(amounts)
        elif whole and ON_TOP.search(words) and whole + sum(noted) not in amounts and not heard["total"]:
            whole = whole + sum(noted) if amounts <= {whole, *noted} and all(x.get("per") in SAME[self.brief.per] for x in form if x.get("amount") in noted) else None
            stands = []
        left = amounts - {whole, *noted} - self._placed()
        if left and sum(amounts - {whole}) != whole and (not everything or left & on_top):
            return                              # there is an amount in it that we do not know the meaning of
        everything = everything or any(WITH_IT.search(p) and not food(p) and not ON_TOP.search(p) for p in self._parts(words))        # "2450 with that"
        if not everything and len(amounts) == 1 and whole != heard["price"] and whole != heard["total"] or len(amounts) == 1 and not everything and (whole in noted or ON_TOP.search(words) or ALSO.search(words)):
            return                              # "there is also 2000 maintenance" is no total
        if not whole or whole < (f.price or 0) / 2:
            return                              # still not clear
        was = f.price
        self._take_whole(whole, words, stands)
        self.muddled = self._one_too_many(heard, words, was)

    def _take_whole(self, whole: int, words: str, apart: list[Charge] = ()) -> None:
        """One number for everything. The charges we know of stay, if it is their sum with the price, or if it tells how much the open one is.
        Else it is their price from now on, and what they had named is somewhere in it. `apart`: named again beside this number."""
        f, b = self.facts, self.brief
        included = self._all_in_it(words)
        open_items = [c for c in f.covers.values() if c.state == "extra" and c.cost is None and c.percent is None]
        if f.price and not apart and not self.whose and not (f.folded and self.muddled):       # "3100 rent", after a price for everything: then the difference is more than one charge
            t = self.reckon()
            unsaid = [c for c in t.left_out if c.amount is None and not c.power and c in (f.charges or ())]
            once = sum(c.amount for c in (*t.left_out, *t.separate) if c.clear and c.per == "once")
            left = whole - t.so_far
            if not unsaid and not open_items and left in (0, once):
                pass
            elif len(unsaid) + len(open_items) == 1 and left > 0 and not included and len([c for c in t.left_out if not c.clear]) == len(unsaid):
                if unsaid:                      # "9000, laundry is extra", then "10200 all together"
                    f.note_charges([replace(c, amount=left, per="once" if b.per == "job" else b.per) if c is unsaid[0] else c for c in f.charges], b.per)
                else:
                    open_items[0].cost = left
            else:
                t = None
            if t:
                for x in b.must_include:
                    if f.covers[x.id].state is None:
                        f.covers[x.id] = Cover("included")
                self.muddled = False
                return
        gone = [c for c in f.charges or () if c not in apart and not c.power and c.per != "if" and not THE_DEPOSIT.fullmatch(c.name) and not (c.clear and in_unit(c, b.per, whole) is None)]
        answered = self._in_an_answer(whole)
        f.folded = answered if included else [*dict.fromkeys([*f.folded, *(c.name for c in gone), *answered, *(x.label for x in b.must_include if f.covers[x.id].state == "extra"), *(["extra charge"] if self.muddled and f.price and not apart and not gone else [])])]
        f.price, self.muddled = whole, False
        for x in b.must_include:
            if f.covers[x.id].state != "none":
                f.covers[x.id] = Cover("included")
        f.note_charges(merged([c for c in f.charges or () if c not in gone], list(apart)), b.per)

    def _in_an_answer(self, price: int) -> list[str]:
        """The questions of the user's that were answered with a charge for the same thing as the price."""
        return [q.label for q in self.brief.questions if (c := self._charge_in(q)) and c.amount and in_unit(c, self.brief.per, price) is not None]

    @staticmethod
    def _comes_before(price: int, extras: set[int], words: str) -> bool:
        """"2200 plus 200 visit" and not "visit 200 extra, so 2200"."""
        at = [(m.start(), int(m[0].replace(",", ""))) for m in re.finditer(r"\d[\d,]*\d|\d", words)]
        first = next((i for i, n in at if n == price), None)
        return first is not None and ON_TOP.search(words) is not None and all(i > first for i, n in at if n in extras)

    def _charge_keys(self) -> dict[tuple, int]:
        """The charges we know of, with what each adds to the total."""
        return {_key(c.name): total(self.amount or 0, [c], self.brief.per).beside for c in self.facts.charges or ()}

    def _deposit_sums(self, words: str, candidate: int | None = None) -> set[int]:
        """Sums of rent plus a one-time deposit/charge, or amounts explicitly called 'total, not a month'."""
        if self.brief.per == "job":
            return set()
        out = not_a_month_numbers(words) if self.brief.per == "month" else set()
        bases = {n for n in (self.facts.price, self.amount, self.so_far, candidate) if n}
        if not bases:
            return out
        extras = {c.amount for c in self.standing if c.amount and (c.deposit or c.clear and c.per == "once")}
        dep_answers = [self.facts.answers.get(q.label, "") for q in self.brief.questions if DEPOSIT.search(f"{q.label} {q.ask['en-IN']}")]
        extras |= {n for a in dep_answers for n in numbers(a) if n >= 100}
        for clause in re.split(r"[.,;!?।\n]+|\b(?:and|but|plus)\b|और|लेकिन|మరియు|కానీ", words, flags=re.I):
            if DEPOSIT.search(clause):
                extras |= {n for n in numbers(clause) if n >= 100}
        dep_text = " ".join([words, *dep_answers])
        if DEPOSIT.search(words):
            bases |= {n for n in numbers(words) - extras if n >= 100}        # "Rent 6500, deposit 8000, total 14500": a rent named only now is one too
        if DEPOSIT.search(words) or dep_answers:
            if re.search(r"\b(?:1|one|a) month\b|एक महीन|ఒక నెల", dep_text, re.I):
                extras |= bases
            if re.search(r"\b(?:2|two) months?\b|दो महीन|రెండు నెల", dep_text, re.I):
                extras |= {2 * b for b in bases}
        if not extras or not (DEPOSIT.search(words) or re.search(r"\bfirst month\b|पहले महीने|మొదటి నెల|\bjoining\b|\bone[- ]time\b", words, re.I) or extras & numbers(words)):
            return out
        return out | {b + d for b in bases for d in (*extras, sum(extras)) if d}

    def _note(self, heard: dict, words: str, whose: str | None = None, either: set[int] = frozenset(), wholes: dict[int, int] = {}) -> bool:
        f, old, move = self.facts, self._deal(), self._open_line()["move"]
        if whose:
            self.whose, f.whole = False, f.price if whose == "all" else None
            self.asked.pop("for_one", None)     # answered: the next unclear one is a question of its own
            f.price = group.each(f.price, self.brief.count) if whose == "all" else f.price
        before = f.price
        moves = self._open_line()["moves"]
        if move in HAGGLE or move in ("confirm", "all_in", "went_up"):
            for i, q in enumerate(self.brief.questions, 1):
                key = f"answer_{i}"
                if q.kind != "yes_no" or not heard[key]:
                    continue
                # A refusal of our offer cannot answer a separate question.
                subject = _content(q.label + " " + q.ask["en-IN"]) - {"check", "now", "today", "right", "available", "availability"}
                spoken = _content(words + " " + (heard["english"] or ""))
                if not subject & spoken and not (GONE.search(words) or GONE.search(heard["english"] or "")):
                    heard[key] = None
        self._note_available(heard, words)
        self._only_if_needed(heard, words)
        power = lambda: any(is_electricity(c.name) for c in self.standing)
        had = power()
        about = move == "meter" or move == "charge_amount" and any(BY_USE.search(c.name) for c in self.standing) or any(m.startswith("ask:") and BY_USE.search(m) for m in moves)
        if (meter := by_the_meter(words, about)) is not None:
            f.meter = meter
            if f.charges:
                f.note_charges([replace(c, per="unclear") if c.by_use else c for c in f.charges], self.brief.per)
        self._own_meters(words, moves)
        for i, q in enumerate(self.brief.questions, 1):
            if answer := heard[f"answer_{i}"]:
                if answer.strip(" .").lower() in NO_ANSWER or re.fullmatch(r"[a-z]+(?:_[a-z]+)+", answer.strip()) or q.kind == "amount" and answer.strip(" .").lower() == "yes" and numbers(f.answers.get(q.label, "")):       # "yes" to an amount we have
                    continue
                if asked_back.is_theirs(answer, words, heard["english"]):
                    self.asked_back.add(f"ask:{q.label}")
                    self.dropped.append(f"{q.label}={answer} (their question)")
                elif numbers(answer) <= said(words):
                    cleaned, dropped_part = _clean_answer(answer, words, heard.get("english") or "")
                    if dropped_part:
                        self.dropped.append(f"{q.label}={answer} -> {cleaned or 'dropped'}")
                    english = next(iter(sentences(heard["english"] or "")), "").strip(" .")
                    if INDIC.search(cleaned or "") and not numbers(cleaned) and not numbers(english) and 0 < len(english) <= 90 and not INDIC.search(english):
                        cleaned = english                        # the answer is shown in English, not half in another script
                    if cleaned:
                        f.answers[q.label] = cleaned
                else:
                    self.dropped.append(f"{q.label}={answer}")

        if move in ("all_in", "confirm") and (ALL_TOLD.search(words) or self._everything(words)):
            amounts = numbers(words) - percents(words)
            if len(amounts) == 1 and not (_is_question(words) or DENIES.search(NO_EXTRA.sub("", words))
                    or ON_TOP.search(NO_EXTRA.sub("", words)) or self._doubtful_offer(words, heard["english"])):
                whole = next(iter(amounts))
                if whole == self.so_far or whole == self.last_amount or move == "all_in" and whole >= (f.price or 0) / 2:
                    # A repeated total is not a new charge or a second price.
                    heard["total"], heard["price"] = whole, None
                    heard["other_charges"] = [x for x in heard["other_charges"] or () if x.get("amount") != whole] or None
                    if move == "all_in":
                        self._take_whole(whole, words)
                        self.asked["all_in"] = 0
                        return self._deal() != old
        if move == "all_in" and self.muddled and not self._amounts(words) and heard["other_charges"]:       # "okay, no maintenance"
            f.note_charges([c for c in f.charges or () if not any(x.get("amount") == 0 and _key(str(x.get("name") or "")) == _key(c.name) and any(changed.taken_back(t, c.name) for t in (words, heard["english"] or "")) for x in heard["other_charges"])] if f.charges is not None else None, self.brief.per)
            self._drop_elsewhere(heard, words)
        if move == "all_in" and self.muddled:
            if not self._named_apart(heard, words):
                self._note_all_in(heard, words)
                self.whose = self.whose or not self.muddled and f.price in either
                if self.muddled and heard["other_charges"]:         # "and 2900 maintenance" is no total, but it is heard
                    self._note_charges(heard, words)
                self._power_missed(words)
                return self._deal() != old
            f.price, f.whole, self.muddled = None, None, False          # "7900 and 2000 maintenance": the charge stays a charge
        for i, _ in enumerate(self.brief.must_include, 1):
            if move in HAGGLE and self.last_amount and heard[f"item_{i}_cost"] == self.last_amount:       # "for my wife's cooking 6500 is too little": that is our offer, not what the food costs
                heard[f"item_{i}"] = heard[f"item_{i}_cost"] = None
        for i, x in enumerate(self.brief.must_include, 1):          # "plus 900 service charge", noted beside the visit charge it is
            same = [y for y in heard["other_charges"] or () if y.get("amount") and y["amount"] in numbers(words) and y.get("per") != "percent" and talks_of(x, str(y.get("name") or ""))]
            if len(same) == 1 and not heard[f"item_{i}_cost"] and (heard[f"item_{i}"] != "included" or ON_TOP.search(words)):
                heard[f"item_{i}"], heard[f"item_{i}_cost"] = "extra", same[0]["amount"]
                heard["other_charges"] = [y for y in heard["other_charges"] if y is not same[0]] or None
        items = {x.id: (heard[f"item_{i}"], heard[f"item_{i}_cost"]) for i, x in enumerate(self.brief.must_include, 1)}
        price, total = heard["price"], heard["total"]
        if move.startswith(("ease:", "ask:", "details", "changed:answer:")):
            other = set().union(*(numbers(f.answers.get(q.label, "")) for q in self.brief.questions if q.kind == "amount"))
            price, total = (None if n in other and n != f.price else n for n in (price, total))      # a deposit is not the price
        ignore = non_rent_numbers(words, self.brief.per) | self._deposit_sums(words, price)
        price, total = (None if n in ignore and n != f.price else n for n in (price, total))
        if f.price is not None and (price not in (None, f.price) or total not in (None, self.amount)):
            bare_q = all(s.rstrip().endswith("?") for s in re.split(r"(?<=[.?!।])\s+", words.strip()) if s.strip()) and not SAYS_YES.search(words)
            starting = re.search(r"\b(?:from|starting(?: at| from)?)\s*(?:rs\.?|₹)?\s*\d|\d\s*(?:onwards|and above|se shuru|से शुरू|से ऊपर|నుంచి మొదలు|నుండి మొదలు|పైన)", words, re.I)
            doubtful = is_range(words) or bool(starting or NOT_SURE_YET.search(words) or HEDGES.search(words))
            if bare_q:
                price = total = None
            elif doubtful:
                price = total = None
                self.muddled = True
        self.guessed_all_in = False
        price, total, items = self._sort_out(price, total, items, heard, words)
        # A remembered charge is not a new one. "8000 food मिलाके" replaces the old
        # room plus food, even if the notes repeat the earlier food cost.
        for x in self.brief.must_include:
            state, cost = items[x.id]
            old_cover = f.covers[x.id]
            if old_cover.state != "extra" or state != "extra" or cost not in (None, old_cover.cost):
                continue
            if cost in numbers(words) or not (price or total):
                continue
            if any((price or total) in numbers(p) and talks_of(x, p) and WITH_IT.search(p)
                   and not (NOT_IN_IT.search(p) or ON_TOP.search(p) or EXCEPT.search(p) or _is_question(p))
                   for p in CLAUSES.split(words)):
                items[x.id] = "included", None
        if move == "covers":                    # "food is included" says nothing about the visit charge we asked about with it
            spoken_of = [x for x in [*self.brief.must_include, *self.usual] if talks_of(x, words)]
            if asked_back.only_asks(words):
                items = {k: (None, None) if state == "included" else (state, cost) for k, (state, cost) in items.items()}
            elif any(THE_REST.search(p) for p in self._yes_to_all(words)[1]) and not self._leaves_out_something(words, heard):       # all we named, but what they set apart
                spoken_of += self._set_apart(words)
                items = {x.id: ("included", None) if x not in spoken_of and f.covers[x.id].state is None and items[x.id][0] is None else items[x.id] for x in self.brief.must_include}
            elif spoken_of and not self._everything(words):
                items = {k: (None, cost) if state == "included" and k not in {getattr(x, "id", None) for x in spoken_of} else (state, cost) for k, (state, cost) in items.items()}
            apart = [x.id for x in self.brief.must_include if x in self._set_apart(words) or x not in spoken_of and self._leaves_out_something(words, heard)]
            items = {k: (None, None) if k in apart and state == "included" else (state, cost) for k, (state, cost) in items.items()}
        self._note_usual(heard, words)
        if ("charges" in moves or move == "covers") and self.price_is_clear:
            # smaller amounts here are extras, not a new price. "All included, 9400" after 9000 is one
            whole = self._everything(words) is not None and not ON_TOP.search(NO_EXTRA.sub(" ", words))
            price, total = (n if n and n in numbers(words) and not DEPOSIT.search(words) and (n > self.amount or whole and n >= self.amount * 0.6) else None for n in (price, total))
            items = {x.id: items[x.id] if talks_of(x, words) else (None, None) for x in self.brief.must_include}
        if self.brief.kind == "service" and AFTER_LOOKING.search(words):
            self.price_after_looking = price is None and total is None
            if not self.price_after_looking:
                self.dropped.append(f"price={price} (only after a look)")
            price = total = None
        elif price is not None and self._is_all_in(price, items, words):
            total, price = price, None
            self.guessed_all_in = not (self._everything(words) or any(talks_of(x, words) for x in self.brief.must_include))
        costs = sum(cost for state, cost in items.values() if state == "extra" and cost)
        if price and costs and price - costs in numbers(words) - self._in_answers(heard) - {cost for _, cost in items.values()} - {x.get("amount") for x in heard["other_charges"] or ()}:
            price -= costs                      # "2000 in total: 1800 for the repair and 200 for the gas"
        named_price = False
        if total is not None and total != self.amount:
            if self._supported(total, words, self.amount):
                named_price, f.price, price = True, total, None
                for x in self.brief.must_include:
                    if f.covers[x.id].state == "extra" or items[x.id][0] == "included" or (f.covers[x.id].state is None and self._everything(words)):
                        f.covers[x.id] = Cover("included")
                items = {k: (None, None) for k in items}
            else:
                self.dropped.append(f"total={total}")
        if price is not None and price != f.price:
            if self._supported(price, words, f.price):
                named_price, f.price = True, price
            else:
                self.dropped.append(f"price={price}")
        for x in self.brief.must_include:
            named_price |= self._note_item(x, *items[x.id], words)

        insists = any(n >= (self.last_amount or 0) / 2 for n in numbers(words)) and self.last_amount not in numbers(words)      # "yes, 1000 is final", after we said 950
        if heard["agreed_to_our_amount"] and self.last_amount and not insists and not named_price and not self.price_after_looking:
            offered = [x.id for x in self.brief.must_include] if move == "budget" else self.covers or [x.id for x in self.brief.must_include]
            f.price, self.whose = self.last_amount, False           # ours is always for one
            for k in offered:
                f.covers[k] = Cover("included")
        if f.price is not None and f.available is None and not self.said_other_day:
            f.available = True
        self._note_charges(heard, words)
        if f.price != before or f.price in wholes:
            f.whole = wholes.get(f.price)
        apart = {_key(c.name) for c in self.standing if c.amount} | {_key(x.label) for x in self.brief.must_include if f.covers[x.id].state == "extra"}
        if f.folded and named_price and {_key(name) for name in f.folded} <= apart:
            f.folded = []                       # "7600 plus 300 maintenance": the parts again
        if f.folded and before and self._amounts(words) and (BASE_ONLY.search(words) or ON_TOP.search(words) or AS_SAID.search(words)) and not (self._everything(words) or ALL_TOLD.search(words) or self._with_the_rest(words, heard)):
            self.muddled = True                 # "9500 everything", then "9000 rent": and with the rest?
        if f.folded and before and f.price not in (None, before) and self._amounts(words) and not (move in OFFERS and f.price == self.last_amount) and not self._with_the_rest(words, heard):
            self.muddled, self.bare, self.others = True, f.price, []           # "10700 in all", then "last 5500": is that with everything? Nothing is agreed before they say
        if f.price and {f.price, self.amount, self.amount + self.extra} & either and not (heard["agreed_to_our_amount"] and f.price == self.last_amount):
            self.whose = True                   # nothing is made of it until they say, also when it is the number we had
        self._drop_elsewhere(heard, words)
        self._power_missed(words)
        self._only_a_guess(words, about)
        if f.price is not None and not self._in_answers(heard) and (missed := self._names_a_charge(heard)):
            f.note_charges([*(f.charges or ()), *map(Charge, missed)], self.brief.per)
        if had and not power():
            f.meter = None                      # taken back. If it comes up again, we have to ask again
        self.muddled = f.price is not None and (self.muddled or self._unexplained(heard, words, old))
        return self._deal() != old

    def _names_a_charge(self, heard: dict) -> list[str]:
        """"Laundry is extra": the name, when the notes have nothing about it. Hindi and Telugu are read in the translation."""
        told = " . ".join(t for t in ([self.history[-1]["text"]] if self.place.lang == "en-IN" else []) + [heard["english"] or ""])
        known = {_key(c.name) for c in self.standing} | {_key(str(x.get("name") or "")) for x in heard["other_charges"] or ()} | {*map(_key, self.facts.folded)}
        names = [re.sub(r"^(?:(?:and|but|also|plus|only|yes|the)\s+)+", "", m[1], flags=re.I) for m in IS_EXTRA.finditer(told) if not NOT_A_CHARGE.search(m[1]) and not is_electricity(m[1])]
        if self._open_line()["move"] == "covers":        # "एसी अलग, बाकी सब शामिल": a part of what we asked about, paid apart
            parts = [p for t in dict.fromkeys((self.history[-1]["text"], told)) for p in CLAUSES.split(NO_EXTRA.sub(" ", t)) if p and (ON_TOP.search(p) or NOT_IN_IT.search(p) or VERE.search(p)) and not (THE_REST.search(p) or re.search(r"\bnot\b|n't\b|\bno\b|नहीं|नही|లేదు|కాదు", p, re.I))]
            names = [k for k, x in PAID_APART.items() if any(x.search(p) for p in parts)] + names
            names = [n for i, n in enumerate(names) if _key(n) not in map(_key, names[:i])]
            told_apart = {k for k in PAID_APART if k in names}
        else:
            told_apart = set()
        return [n for n in dict.fromkeys(names) if _key(n) and not {*_key(n)} & POINTS and _key(n) not in known and (n in told_apart or not any(talks_of(x, n) for x in (*self.brief.must_include, *self.usual))) and numbers(n) == set()]

    def _power_missed(self, words: str) -> None:
        """"Electricity is separate", in plain words and in no note of ours: it stands."""
        f = self.facts
        plain = any(BY_USE.search(p) and (ON_TOP.search(p) or by_the_meter(p)) and not (DENIES.search(p) or WAITS.search(p) or MAYBE.search(p) or p.rstrip().endswith("?") or self._amounts(p)) for p in re.split(r"(?<=[.,;!?।])\s+", NO_EXTRA.sub(" ", words)))
        if not plain or f.price is None or any(is_electricity(c.name) for c in self.standing) or any(is_electricity(x.label) for x in self.brief.must_include):
            return
        if "Electricity" in f.usual:
            f.usual["Electricity"] = "extra"
        else:
            f.note_charges([*(f.charges or ()), Charge("electricity")], self.brief.per)

    def _of_a_meter(self, part: str) -> bool:
        """"Water is separate": that charge stands, so nothing is unexplained."""
        return any(OWN_METER[k].search(part) for c in self.standing if not c.clear and (k := meter_of(c.name)))

    def _only_a_guess(self, words: str, asked: bool) -> None:
        """"By the meter, around 300", with no unit: nobody can name that amount beforehand, so it is by the meter."""
        self.estimated = {n for n in estimates(words, asked) if n < (self.facts.price or 0) / 2} if any(c.by_use for c in self.standing) else set()
        said = own_meters(words, next((k for c in self.standing if not c.settled and (k := meter_of(c.name))), None))
        by_use = lambda c: is_electricity(c.name) and by_the_meter(words, asked) or said.get(meter_of(c.name))
        if any(c.per == "unclear" and c.amount and by_use(c) for c in self.facts.charges or ()):
            self.estimated |= {c.amount for c in self.facts.charges if c.per == "unclear" and by_use(c) and c.amount}
            self.facts.note_charges([Charge(c.name, None, "meter") if c.per == "unclear" and by_use(c) else c for c in self.facts.charges], self.brief.per)

    def _own_meters(self, words: str, moves: list[str]) -> None:
        """Water by the meter works like electricity: paid beside the price, and named with it."""
        f = self.facts
        asked = {meter_of(c.name) for c in self.standing if not c.settled} if moves[0] == "charge_amount" else {meter_of(m[4:]) for m in moves if m.startswith("ask:")}
        said = own_meters(words, asked.pop() if len(asked) == 1 else None)
        f.own_meter = [k for k in dict.fromkeys([*f.own_meter, *said]) if said.get(k, True)]
        if said and f.charges:
            f.note_charges([replace(c, per="unclear") if c.by_use and said.get(meter_of(c.name)) is False else c for c in f.charges], self.brief.per)
        for k in (k for k, yes in said.items() if yes and not any(talks_of(x, k) for x in self.brief.must_include)):
            if usual := next((u.label for u in self.usual if meter_of(u.label) == k), None):
                f.usual[usual] = "extra"
            elif not any(meter_of(c.name) == k for c in self.standing):
                f.note_charges([*(f.charges or ()), Charge(k)], self.brief.per)

    def _drop_elsewhere(self, heard: dict, words: str) -> None:
        """"Okay, no maintenance", when it is in the price for everything or only in an answer."""
        f, texts = self.facts, (words, heard["english"] or "")
        for name in [str(x.get("name") or "") for x in heard["other_charges"] or () if x.get("amount") == 0]:
            if not any(changed.taken_back(t, name) for t in texts) or any(map(KEEPS.search, texts)):
                continue
            if _key(name) in map(_key, f.folded):
                f.folded, self.muddled = [n for n in f.folded if _key(n) != _key(name)], True         # what is left of it, they have to say
            for q in self.brief.questions:
                if (c := self._charge_in(q)) and _key(c.name) == _key(name):
                    f.answers[q.label] = "no extra charge"

    def _sort_out(self, price: int | None, total: int | None, items: dict, heard: dict, words: str) -> tuple:
        """One reading of the amounts they said: what the price is without the charges named next to it, and nothing that is only a sum of what we know."""
        f, spoken = self.facts, numbers(words)
        if self.price_is_clear and self.has_extras and ON_TOP.search(words):       # "2200 plus 200 visit": say so even if the notes left the 200 out
            for x in self.brief.must_include:
                c = f.covers[x.id]
                if c.state == "extra" and c.cost in spoken and talks_of(x, words):
                    items[x.id] = "extra", c.cost
        charges = {_key(str(x.get("name") or "")): x["amount"] for x in heard["other_charges"] or () if x.get("amount") and x["amount"] in spoken and x.get("per") in SAME[self.brief.per] and x.get("per") != "percent"
                   and not any(talks_of(i, str(x.get("name") or "")) for i in self.brief.must_include)}
        if ON_TOP.search(words):                # "9500 plus 500 maintenance", when we know of the 500: it still comes on top
            charges |= {_key(c.name): c.amount for c in f.charges or () if c.clear and c.per in SAME[self.brief.per] and c.per != "percent" and c.amount in spoken and c.amount not in (price, total)}
        rent = (BASE_ONLY.search(words) or AS_SAID.search(words)) and not (self._everything(words) or ALL_TOLD.search(words))        # "rent 3000" is the rent, also when it is what everything came to
        costs = {k: cost for k, (state, cost) in items.items() if state == "extra" and cost and cost in spoken}
        beside = sum(charges.values()) + sum(costs.values())
        parts = [p for clause in CLAUSES.split(words.split(" . ")[0]) if clause for p in group.JOINS.split(clause)]
        again = price and sum(price in numbers(p) for p in parts) > sum(price == x.get("amount") for x in heard["other_charges"] or ()) + sum(price == cost for cost in costs.values())       # "4500, plus 4500 for parts"
        if price and price in {*charges.values(), *costs.values()} and price != f.price and len(spoken) > 1 and f.price and not again:
            price = None                        # "AC is 1000 extra"
        if price and f.price and price != f.price and not again and any(price == x.get("amount") for x in heard["other_charges"] or ()):
            price = None
        if f.price and (any(not c.power for c in f.charges or ()) or self._in_an_answer(f.price)) and not ON_TOP.search(words) and not {x.get("amount") for x in heard["other_charges"] or () if x.get("amount")} & spoken - {price, total} and (self._everything(words) or ALL_TOLD.search(words)) and (whole := next((n for n in (total, price, *(spoken if len(spoken) == 1 else ())) if n and n in spoken and n >= (f.price or 0) / 2), None)) and len({n for n in spoken if n >= whole / 2}) == 1:
            # one number for everything: the charges we know of are inside it
            self._take_whole(whole, words)
            heard["other_charges"] = [x for x in heard["other_charges"] or () if x.get("amount") and _key(str(x.get("name") or "")) not in charges and _key(str(x.get("name") or "")) not in [_key(c.name) for c in f.charges or ()]] or None
            return None, None, {k: (None, None) for k in items}
        if beside:
            for whole in (total, price):
                if whole and whole - beside in spoken - self._in_answers(heard) - {*charges.values(), *costs.values()} - {x.get("amount") for x in heard["other_charges"] or ()}:              # "9500 in all: 9000, and 500 maintenance"
                    price, total = whole - beside, None
                    break
                if whole and f.price and not rent and whole - beside in (f.price, self.amount) and not self._comes_before(whole, {*charges.values(), *costs.values()}, words):          # "so 9500 with maintenance": the price is what it was
                    price = total = None
                    break
            else:
                if total and ON_TOP.search(words) and not self._everything(words):
                    price, total = total, None                      # "2200 plus 200 visit", noted as a total
                elif total and total in spoken and sum(charges.values()):
                    heard["other_charges"] = [x for x in heard["other_charges"] if _key(str(x.get("name") or "")) not in charges]       # it is in that total
        elif self.price_is_clear:
            if price and self.has_extras and price != f.price and price + self.amount - f.price in spoken:
                total = None                    # "7000, so 8500 with food": the food still costs what it did
                items = {k: (None, None) if f.covers[k].state == "extra" else v for k, v in items.items()}
            known = {self.so_far} | ({self.amount} if self.amount != f.price else set())
            if self.so_far != f.price and not rent and known & {price, total} and not (price == f.price and total is None):
                price = total = None            # they added up what we know: nothing new
        return price, total, items

    def _only_if_needed(self, heard: dict, words: str) -> None:
        """"Parts extra if needed": noted as that, also when the notes left it out."""
        for text in dict.fromkeys((words, heard["english"] or "")):
            parts = [p for clause in re.split(r"[.,;!?।\n]+", text) if clause for p in group.JOINS.split(clause) if p.strip()]
            for p in [p for p in parts if WAITS.search(p)]:
                form, about = heard["other_charges"] or [], lambda x: set(_key(str(x.get("name") or ""))) & {w for t in p.split() for w in _key(t)}
                free = [x for x in form if x.get("amount") != 0 and x.get("per") != "if" and (x.get("amount") is None or x["amount"] in numbers(p))]
                mine = [x for x in free if about(x)] or [x for x in free if (PARTS.search(p) and PARTS.search(str(x.get("name") or ""))) or not any(set(_key(str(x.get("name") or ""))) & {w for t in q.split() for w in _key(t)} for q in parts)][:1]
                for x in mine:
                    x["per"] = "if"
                if not mine and ON_TOP.search(p) and not any(x.get("per") == "if" for x in form) and not any(c.per == "if" for c in self.facts.charges or ()):
                    heard["other_charges"] = [*form, dict(name="parts" if PARTS.search(p) else "extra charge", amount=None, per="if")]
        if self.brief.per == "job" and self._open_line()["move"] == "charge_amount" and DEPENDS.search(words) and not numbers(words):       # "how much is it?" "Depends on what it needs"
            self.facts.note_charges([replace(c, per="if") if not c.settled and c.amount is None and PARTS.search(c.name) else c for c in self.facts.charges or ()] or self.facts.charges, self.brief.per)

    def _note_charges(self, heard: dict, words: str) -> None:
        f, line = self.facts, self._open_line()
        asked, form = line["moves"][0] == "charges" == line["moves"][-1], heard["other_charges"]
        usual = lambda u, name: talks_of(u, name) and (u.label != "Electricity" or is_electricity(name))       # an electrician is not the electricity
        for x in form or ():                    # "electricity is separate": kept with the usual things
            for u in self.usual:
                if x.get("amount") is None and usual(u, str(x.get("name") or "")):
                    f.usual[u.label] = "extra"
        form = form and [x for x in form if x.get("amount") is not None or not any(usual(u, str(x.get("name") or "")) for u in self.usual)]
        plainly = NOTHING_ELSE if line["move"] in ("covers", "price", "charge_amount", "meter") else NO_OTHER
        if not form and not heard.get("unsure") and line["move"] != "confirm" and plainly.search(words) and numbers(words) <= {f.price, self.amount}.union(*(numbers(str(heard.get(f"answer_{i}") or "")) for i in range(1, len(self.brief.questions) + 1))):
            form = []                           # the notes missed a plain "nothing else"
        answered = [heard.get(f"answer_{i}") or self.facts.answers.get(q.label) for i, q in enumerate(self.brief.questions, 1) if DEPOSIT.search(q.ask["en-IN"])]
        if form and any(answered):          # a deposit we ask about has its own answer
            rest = [x for x in form if not (THE_DEPOSIT.fullmatch(str(x.get("name") or "")) and (x.get("amount") is None or x["amount"] in numbers(" ".join(map(str, filter(None, answered))))))]
            if not rest:
                if f.charges is None and (asked or NOTHING_ELSE.search(words)):
                    f.note_charges([], self.brief.per)
                return
            form = rest
        if any(THE_DEPOSIT.fullmatch(str(x.get("name") or "")) and x.get("amount") is None for x in form or ()) and "Deposit" not in f.answers:
            told = [m[0] for t in (words, heard["english"] or "") for p in re.split(r"[,.;!?।]", t) if DEPOSIT.search(p) and (m := MONTHS.search(p))]
            f.answers |= dict(Deposit=told[0]) if told else {}
        for x in [x for x in form or () if PENALTY.search(str(x.get("name") or "")) and x.get("per") != "month"]:       # only if something goes wrong: told to the user, but not a part of the price
            form = [y for y in form if y is not x]
            f.answers[_heading(x["name"])] = (f"₹{rupees(x['amount'])}, " if x.get("amount") and x["amount"] in numbers(words) else "") + "only when it applies"
            if not form:
                return
        heard_as = words, heard["english"] or ""
        refuses = KEEPS.search(words) or (CANNOT.search(words) or DENIES.search(NO_PROBLEM.sub("", words))) and not WILL_NOT_TAKE.search(words)
        if form is None:
            return
        if refuses:                             # a charge goes only if the notes say it was dropped and the words are no refusal
            form = [x for x in form if x.get("amount") != 0 or any(changed.taken_back(t, str(x.get("name") or "")) for t in heard_as) and not any(map(KEEPS.search, heard_as))]
        if not form:                            # silence about charges is not "none", nor is an answer with an amount in it
            if f.charges is None and (NOTHING_ELSE.search(words) or asked and not any(n >= 20 for n in numbers(words))):
                f.note_charges([], self.brief.per)
            return
        found, dropped = heard_charges(form, words, f.charges, heard["english"], self.brief.per == "month")
        self.dropped += dropped
        prices = {n for n in (f.price, self.amount) if n}      # the price again is not a charge on top of it
        found = [replace(c, amount=None, per="unclear") if c.amount in prices and c.per != "percent" and not any(_key(k.name) == _key(c.name) and k.amount == c.amount for k in f.charges or ()) and not self._by_name(c, words) else c for c in found if not any(talks_of(x, c.name) for x in self.brief.must_include)]
        if not (HEDGES.search(words) or NO_LONGER.search(words)):       # "laundry, as I said" changes nothing: what we heard stands
            found = [next((k for k in f.charges or () if c.amount is None and k.clear and _key(k.name) == _key(c.name)), c) for c in found]
        if found:
            f.note_charges(merged(f.charges, found, naming=self._open_line()["move"] in ("charge_amount", "confirm")), self.brief.per)

    @staticmethod
    def _by_name(c: Charge, words: str) -> bool:
        """"1800, plus 1800 for parts": the same number as the price, but said for the charge."""
        parts = [p for clause in CLAUSES.split(words) if clause for p in group.JOINS.split(clause)]
        names = "|".join(map(re.escape, {*_key(c.name), *c.name.lower().split()} - {"charge", "charges", "fee"}))
        return bool(names) and any(c.amount in numbers(p) and re.search(rf"\b(?:{names})", p, re.I) for p in parts)

    def _note_usual(self, heard: dict, words: str) -> None:
        """Only what they named, or a yes to all of it, counts. The rest stays "not mentioned"."""
        line, known = self._open_line(), self.facts.usual
        asked = line["move"] == "covers"
        if asked_back.only_asks(words):
            return
        yes, plainly = self._yes_to_all(words) if asked else (False, [])
        apart = self._set_apart(words) if asked else []
        for i, u in enumerate(self.usual, 1):
            if u in apart:                      # "AC is separate, the rest is included" is no yes about the electricity
                known[u.label] = said if (said := heard.get(f"usual_{i}")) != "included" else known[u.label]
            elif talks_of(u, words):
                known[u.label] = heard.get(f"usual_{i}") or known[u.label] or ("included" if any(talks_of(u, part) for part in ([words] if yes and not NOT_IN_IT.search(NO_EXTRA.sub(" ", words)) else plainly)) else None)
            elif yes and known[u.label] is None:
                known[u.label] = "included"

    def _yes_to_all(self, words: str) -> tuple[bool, list[str]]:
        """Is this a yes to all the things we just named? "Yes, all included, nothing extra" is. "All, only electricity is separate" is one to the others.
        Also the parts of it that plainly say yes."""
        things = [*self.brief.must_include, *self.usual]
        asides = [s for s in re.split(r"(?<=[.?!।])\s+", words) if not s.endswith("?")]
        words = " ".join(asides) if any(self._everything(s) for s in asides) else words      # "it is all in there! Shall I send a separate bill?"
        words = " ".join(s for s in re.split(r"(?<=[.?!।])\s+", words) if not (s.endswith("?") and THE_REST.search(s) and not asked_back.only_a_tag(s)))
        parts = [p for p in CLAUSES.split(NO_PROBLEM.sub("", NO_EXTRA.sub(" ", words))) if p and p.strip()]
        parts = [p for p in parts if not THE_REST.search(p) or IS_IN_IT.search(p) or EXCEPT.search(p)]       # "the rest I'll tell you when you come" says nothing yet
        against = [p for p in parts if DENIES.search(p) or NOT_IN_IT.search(p) or EXCEPT.search(p) or HEDGES.search(p)]
        plainly = [p for p in parts if p not in against and (self._everything(p) or SAYS_YES.search(p) or THE_REST.search(p))]
        if any(THE_REST.search(p) for p in plainly):
            return True, plainly                # "food is extra, 800. The rest is included": all we named, but what they set apart
        if any(not any(talks_of(x, p) for x in things) for p in against):
            return False, []                    # a no to we do not know what
        whole = any(self._everything(p) for p in plainly) or bool(plainly) and not against and NO_EXTRA.search(words) is not None        # "yes, food is included, no other charges"
        return bool(whole or plainly and not against and not any(talks_of(x, words) for x in things)), plainly

    @staticmethod
    def _leaves_out(part: str) -> bool:
        return any(x.search(part) for x in (DENIES, NOT_IN_IT, EXCEPT, ON_TOP, APART))

    def _leaves_out_something(self, words: str, heard: dict) -> bool:
        """"Thali is not there, the rest is included": it may be a part of what the user needs, so that is asked about by name."""
        if not THE_REST.search(words):
            return False
        noted = [k for x in heard["other_charges"] or () for k in _key(str(x.get("name") or ""))]
        known = lambda p: A_CHARGE.search(p) or any(k in p.lower() for k in noted) or any(talks_of(x, p) or part_of(x, p) for x in (*self.brief.must_include, *self.usual))
        parts = [p for p in CLAUSES.split(NO_EXTRA.sub(" ", words)) if p and p.strip()]
        return any(self._leaves_out(p) and not THE_REST.search(p) and _content(PLAIN_NO.sub(" ", p)) and not known(p) for p in parts)

    def _set_apart(self, words: str) -> list:
        """The things we just asked about of which they leave out a part: "lunch we don't give, the rest is included". That is no yes to the food."""
        rest, parts = THE_REST.search(words), [p for p in CLAUSES.split(NO_EXTRA.sub(" ", words)) if p and p.strip()]
        says_yes = lambda p: bool(self._everything(p) or SAYS_YES.search(p) or IS_IN_IT.search(p))
        return [x for x in (*self.brief.must_include, *self.usual) if any(part_of(x, p) and (self._leaves_out(p) or rest and not says_yes(p) and not any(talks_of(x, q) and says_yes(q) and not self._leaves_out(q) for q in parts)) for p in parts)]

    def _has_sweetener(self) -> bool:
        """They have already told us that it is in the price."""
        extra = sweetener(self.brief)
        told = [h["text"] for h in self.history if h["who"] == "them" and extra and talks_of(extra, h["text"])]
        return any(not (NOT_IN_IT.search(t) or DENIES.search(NO_PROBLEM.sub("", t))) for t in told)

    def _notice_a_raise(self, moves: list[str], known: dict[tuple, int]) -> None:
        """A total above the lowest they ever said, for the same things or more, is never accepted without asking about it, and is shown to the user.
        A charge they name because we asked what else there is to pay completes the price they gave. It is not a rise."""
        charges = self._charge_keys()
        if {m.partition(":")[0] for m in moves} & {"open", "open_practice", "available", "price", "covers", "item", "cost", "charges"}:
            self.disclosed |= charges.keys() - known.keys()
        new = sum(charges[k] for k in self.disclosed & charges.keys() if charges[k] and not known.get(k))
        self.disclosed -= {k for k in charges if charges[k]}
        now, f = self.so_far, self.facts        # with an unclear charge it is at least this much
        was = self.last_total
        if new:
            self.lowest = {k: n + new for k, n in self.lowest.items()}
            self.first_total = self.first_total and self.first_total + new
            was = was and was + new
        if now is None or not all_clear(self.standing) and now <= min(self.lowest.values(), default=now):
            return
        self.last_total = now
        self.first_ask = self.first_ask or now
        self.first_total = self.first_total or now
        low = min((n for covers, n in self.lowest.items() if set(covers) >= set(self.covers)), default=None)
        if low is None or now <= low:
            f.raised_from = self.raise_to = None
        else:
            f.raised_from = low
            if now > (was or 0):                # a new rise, however they got there
                self.raise_to = now
        self.lowest[self.covers] = min(now, self.lowest.get(self.covers, now))

    def _which_is_right(self, move: str, before: dict, words: str, heard: dict) -> None:
        """We asked which of the two holds. "The first one", or only the number, is an answer too. What is not plain changes nothing."""
        if move == "went_up":
            f, was = self.facts, self.earlier_deal
            if (changed.picked(words) == "first" or changed.LOWER_ONE.fullmatch(words.split(" . ")[0]) or changed.LOWER_ONE.fullmatch(heard["english"] or "")) and not self._amounts(words) and f.raised_from and self.so_far == self.last_total:
                if was:
                    f.price, f.covers, f.whole = was.price, was.covers, was.whole
                    f.note_charges(was.charges, self.brief.per)
                else:
                    self.muddled = True         # an earlier price we no longer have the parts of: they say it once more
            return
        key = move.partition(":")[2]
        c = move.startswith("changed:") and next((c for c in self.facts.changed if c["key"] == key), None)
        if not c:
            return
        old, (kind, _, name), now = tuple(c["was"]), key.partition(":"), changed.told(self.facts, self.brief).get(key)
        if c.get("same_turn"):
            choice = changed.resolve_same_turn(key, old, tuple(c["now"]), words, heard.get("english") or "", heard, self.brief)
            if choice is not None:
                if kind == "answer":
                    self.facts.answers[name] = choice
                elif kind == "item":
                    self.facts.covers[name] = Cover(choice)
                elif kind == "usual":
                    self.facts.usual[name] = choice
                self.facts.changed = [x for x in self.facts.changed if x["key"] != key]
                self.clashes = [k for k in self.clashes if k != key]
                return key
            return None
        only_old = kind == "answer" and bool(numbers(old[0])) and numbers(old[0]) == {n for n in numbers(words) if n >= 10 or n in numbers(old[0])}
        if now != before.get(key):
            if only_old and now == old and not changed.plain(re.sub(r"\d[\d,]*", " ", words)):          # "5000 was wrong", noted as 5000
                self.facts.answers[name] = before[key][0]
            return
        if key == "charges":
            gone = [x for x in self.facts.charges or () if tuple((x.name, x.amount, x.per)) not in list(map(tuple, old)) and any(changed.taken_back(t, x.name) for t in (words, heard["english"] or "")) and not KEEPS.search(words) and not self._amounts(words)]
            if not gone and not old and heard["other_charges"] == [] and (DENIES.search(words) or NOTHING_ELSE.search(words)) and not (KEEPS.search(words) or changed.OPEN.search(words) or self._amounts(words) or any(re.search(rf"{WORD_START}{re.escape(x.name)}", t, re.I) for x in self.facts.charges or () for t in (words, heard["english"] or "")) and not re.search(r"\b(?:don't|do not|won't|not) (?:take|charge|have|ask)\b", words, re.I)):
                gone = list(self.facts.charges or ())
            if gone:
                return self.facts.note_charges([x for x in self.facts.charges if x not in gone], self.brief.per)
        if not (changed.picked(words) == "first" and not self._amounts(words) or only_old and changed.plain(re.sub(r"\d[\d,]*", " ", words))):
            return
        if kind == "answer":
            self.facts.answers[name] = old[0]
        elif kind == "item":
            self.facts.covers[name] = Cover(*old)
        elif kind == "usual":
            self.facts.usual[name] = old[0]
        else:
            self.facts.note_charges([Charge(*x) for x in old], self.brief.per)

    def _notice_a_change(self, move: str, before: dict, asked_for: int | None) -> None:
        """What they say now against what they said before, on this call or an earlier one. Asked about once, and both are kept for the user."""
        f, now, n = self.facts, changed.told(self.facts, self.brief), 2 * self.heard_turns - 1
        less = bool(asked_for and self.amount and self.amount < asked_for)           # "7000 then, but without food" is an offer
        for key, value in now.items():
            was = before.get(key)
            if was is None or was == value or not changed.clash(key, was, value) or move == "details" or less or changed.lower(was, value) and (move in HAGGLE or move.startswith("ease:")):
                continue
            old = next((c for c in f.changed if c["key"] == key), None)
            if old:
                old |= dict(n_after=n, r_after=None)          # it moved once more: the first one stands beside the last
                continue
            m = f.moments.get(key) or {}
            f.changed.append(dict(key=key, was=list(was), n_before=m.get("n"), r_before=m.get("round"), n_after=n, r_after=None))
            if not self.raise_to:                             # else we ask about the new total anyway
                self.clashes.append(key)
        if self.raise_to and not any(c["n_after"] == n and c["r_after"] is None and c["key"] != "price" for c in f.changed):
            m = f.moments.get(f"price:{f.raised_from}") or {}
            f.changed = [c for c in f.changed if c["key"] != "price"] + [dict(key="price", was=[f.raised_from], now=self.raise_to, n_before=m.get("n"), r_before=m.get("round"), n_after=n, r_after=None)]
        for c in f.changed:
            if c["key"] == "price" and f.raised_from and self.so_far and self.so_far != c["now"]:          # "I meant 8500": the card shows where it stands now
                c |= dict(was=[f.raised_from], now=self.so_far, n_after=n, r_after=None)
        f.changed = [c for c in f.changed if c.get("same_turn") or (f.raised_from if c["key"] == "price" else c["key"] in now and changed.clash(c["key"], tuple(c["was"]), now[c["key"]]))]      # back to what they said first: nothing changed
        self.clashes = [k for k in self.clashes if any(c["key"] == k for c in f.changed)]
        self._remember(n)

    def _notice_same_turn_clash(self, heard: dict, words: str, english: str) -> None:
        """One reply that contradicts itself: ask once right then, unless hurried. Keep both if unresolved."""
        f, n = self.facts, 2 * self.heard_turns - 1
        for key, before_val, after_val in changed.same_turn_clashes(self.brief, heard, words, english):
            if any(c["key"] == key for c in f.changed):
                continue
            f.changed.append(dict(key=key, was=list(before_val), now=list(after_val), same_turn=True, n_before=n, r_before=None, n_after=n, r_after=None))
            if not self._in_a_hurry() and not self.asked.get(f"changed:{key}") and key not in self.clashes and not self.raise_to:
                self.clashes.append(key)

    def _remember(self, n: int) -> None:
        now = {k: list(map(lambda x: list(x) if isinstance(x, tuple) else x, v)) for k, v in changed.told(self.facts, self.brief).items()}
        if self.so_far:
            now[f"price:{self.so_far}"] = []
        for key, value in now.items():
            if key not in self.facts.moments or self.facts.moments[key]["value"] != value:
                self.facts.moments[key] = dict(value=value, n=n)

    def _unknown(self) -> list[Item]:
        return [i for i in self.brief.must_include if self.facts.covers[i.id].state is None]

    def _usual_unknown(self) -> list[Item]:
        return [u for u in self.usual if not self.facts.usual.get(u.label)]

    def _denied(self, item: Item, words: str) -> bool:
        """"No food", said as "food नहीं" or "భోజనం లేదు"."""
        names = "|".join(re.escape(w) for w in (*item.words, *item.say.values(), item.label) if w)
        return re.search(rf"(?:{names})\S*\s+(?:\S+\s+)?(?:नहीं|లేదు|ఉండదు)", words, re.I) is not None

    def _note_item(self, item: Item, state: str | None, cost: int | None, words: str) -> bool:
        """Write down whether the price covers this item. Returns True if a new amount was named."""
        c, move = self.facts.covers[item.id], self._open_line()["move"]
        about_it = bool({"covers", f"item:{item.id}", f"cost:{item.id}", f"changed:item:{item.id}"} & set(self._open_line()["moves"])) or talks_of(item, words) or (state == "included" and self._everything(words))
        if state in ("extra", "none") and c.state == "included" and cost is None and not NOT_IN_IT.search(words) and not self._denied(item, words):
            state = None
        if state == "none" and re.search(r"\b(?:charge|fee)s?\b", item.label, re.I) and not CANNOT.search(words):
            state = "included"                  # "there is no visit charge"
        if (state == "extra" or state is None and c.state is None and numbers(words)) and cost is None and talks_of(item, words) and WITH_IT.search(words) and not NOT_IN_IT.search(NO_EXTRA.sub(" ", words)) and not ON_TOP.search(NO_EXTRA.sub(" ", words)) and not percents(words):
            state = "included"                  # "2100 in all, with the visit charge"
        if state and about_it and state != c.state:
            c = self.facts.covers[item.id] = Cover(state)
        rates = percents(words)
        if c.state == "extra" and about_it and len(rates) == 1 and (cost is None or cost in rates):
            c.cost, c.percent = None, min(rates)      # "18% GST extra" is worked out from the price
            return False
        if cost is None or cost == c.cost or not about_it:
            return False
        if c.state == "included" or not self._supported(cost, words, c.cost):
            self.dropped.append(f"{item.id}={cost}")
            return False
        if c.state is None:
            c.state = "extra"
        c.cost, c.percent = cost, None
        return True

    def _is_all_in(self, price: int, items: dict, words: str) -> bool:
        """We named a price with everything in it and they answered with one number: it covers everything too."""
        f = self.facts
        if not (f.price and self.has_extras and self.price_is_clear) or len({n for n in numbers(words) if n >= f.price / 4}) != 1:
            return False
        if self._open_line()["move"] not in HAGGLE:
            return False
        extras = [x for x in self.brief.must_include if f.covers[x.id].state == "extra"]
        bare = NO_EXTRA.sub(" ", words)
        if (self._everything(words) or ALL_TOLD.search(words)) and not (ON_TOP.search(bare) or NOT_IN_IT.search(bare)):
            return True                         # "2200, all together", whatever the notes made of the visit charge
        if price == f.price and self._open_line()["move"] == "confirm" and self._open_line().get("in_parts") and not DENIES.search(NO_PROBLEM.sub("", words)) and (ON_TOP.search(words) or not (WITH_IT.search(words) or self._everything(words))):
            return False                        # we said "8800 plus 1500 for food", and they say "yes, 8800"
        if price == f.price and self._open_line()["move"] in ("went_up", "confirm") and not (BASE_ONLY.search(words) or ON_TOP.search(bare) or any(talks_of(x, words) for x in extras)):
            return True                         # we said 2500 and they say "no, 2200"
        if NOT_IN_IT.search(words) and not self._everything(words):
            return False
        if any(talks_of(x, words) for x in extras) or self._everything(words):
            return not any(items[x.id][0] == "extra" for x in extras)     # "6500 for the room, food is extra" is the room alone
        if BASE_ONLY.search(words):
            return False
        # we said "2100 with everything in it" and they said "2200": theirs is with everything too. The read-back says so again
        return price > f.price or self._open_line()["move"] in (*OFFERS, *RIVALS) and self.last_amount is not None

    def _mood_question(self, our_line: str, words: str) -> dict:
        return dict(state={"caller asked": our_line, "they replied": words, "price in question": self.amount}, questions={
            "price": {
                "type": "choice",
                "instructions": "How did the person treat their price in this reply?",
                "criteria": {
                    "firm": "States the price, or says yes to it, plainly",
                    "vague": "Avoids committing: 'we will see', 'around', 'maybe', 'come and then we will talk', 'after checking'",
                    "refused": "Says no to the price the caller named, or will not go lower",
                    "withdrawn": "Takes back the price they gave earlier, or says it no longer holds",
                    "unrelated": "Talks about something else and says nothing new about the price",
                },
            }})

    async def _price_mood(self, our_line: str, words: str) -> str:
        answers = await self._ask(self._mood_question(our_line, words), self.client.decide)
        chances = answers["price"]["probabilities"]
        top = max(chances, key=chances.get)
        return "unsure" if top == "firm" and chances["firm"] < FIRM_ENOUGH else top

    def _placed(self) -> set[int]:
        """Every number we have written down somewhere."""
        f = self.facts
        return {n for n in (f.price, self.amount, self.so_far, *(c.cost for c in f.covers.values()), *(c.amount for c in f.charges or ()), *self.estimated) if n} | set().union(*map(said, f.answers.values()))

    @staticmethod
    def _doubtful_offer(words: str, english: str | None) -> bool:
        return any(TAKES_BACK.search(t) or CONDITIONAL.search(t) or REJECTS_PRICE.search(t)
                   or trust.not_a_yes(t) in ("not sure", "only after a look") for t in (words, english or ""))

    def _post_quote(self, words: str, firm: bool, clip: str | None, our_line: str, offered: bool = False) -> None:
        answering = None if {self.amount, self.so_far} & numbers(words) else our_line
        turn, last = self.place_turns, self.board.latest(self.place.id)
        if last and last.amount == self.so_far and not {self.amount, self.so_far} & numbers(words):
            words, clip, turn, answering = last.said, last.clip, last.turn, last.answering   # "yes, fixed": play the line that has the price
        elif self.brief.count and words == self.history[-1].get("check"):
            words = self.history[-1]["text"]      # their own words, with the amount as they said it
        self.board.add(Quote(self.place.id, self.place.name, self.so_far, self.covers, firm, words, turn, clip, answering, *self._not_in_it(), offered=offered))

    def _not_in_it(self) -> tuple[tuple, bool]:
        t = self.reckon()
        return tuple((c.name, c.amount, c.per) for c in t.separate), bool(t.left_out)

    def _without_parts(self, words: str, line: dict) -> str:
        """"8800 plus 1500", after we said just that: the 1500 is the food we named, and it is no "8800 plus something"."""
        for c in self.facts.covers.values() if line.get("in_parts") else ():
            if c.cost and c.cost in numbers(line["text"]):
                words = re.sub(rf"(?:\bplus\b|\+|प्लस|ప్లస్)\s*(?:₹|rs\.? ?)?{c.cost // 1000 or ''},?{c.cost % 1000:03d}\b" if c.cost >= 1000 else rf"(?:\bplus\b|\+|प्लस|ప్లస్)\s*(?:₹|rs\.? ?)?{c.cost}\b", " ", words, flags=re.I)
        return words

    @staticmethod
    def _hesitates(words: str, english: str) -> bool:
        asks = any(s.rstrip().endswith("?") for s in re.split(r"(?<=[.?!।])\s+", words)) and not SAYS_YES.search(words)
        return asks or any(HEDGES.search(t) or NOT_SURE_YET.search(t) for t in (words, english))

    def quote_source(self, quote: Quote) -> int | None:
        """A written call has no clip. Its quote points to an owner's turn."""
        if quote.clip:
            return next((i for i, h in enumerate(self.history) if h.get("clip") == quote.clip), None)
        turns = [i for i, h in enumerate(self.history) if h["who"] == "them"]
        if 1 <= quote.turn <= len(turns):
            source = turns[quote.turn - 1]
            if self.history[source]["text"] == quote.said:
                return source
        return None

    async def _check_price(self) -> None:
        """Before we write "said yes", a second check: is the final price really in their own words?"""
        amount, n = self.amount, self.brief.count
        whole = lambda text: n and amount not in numbers(text) and next((a for a in sorted(numbers(text)) if a >= 50 and group.each(a, n) == amount), None)       # "24000 for all three"
        reply, asked = self.history[-1], self._open_line()["price_only"]       # the check is about this one amount; other charges are compared in `terms`
        base = self.facts.price if self._open_line().get("in_parts") and self.facts.price in numbers(reply["text"]) and amount not in numbers(reply["text"]) else None       # "yes, 8800", after "8800 plus 1500 for food"
        tries = [(self._open_line()["line"] if base else asked, reply, [])]
        quote = self.board.latest(self.place.id)
        source = self.quote_source(quote)
        # A written reply with a visit time can still confirm the earlier quote.
        # Never use it to override a different amount or a doubtful read-back.
        timed_yes = (CLOCK.search(reply["text"]) and not numbers(CLOCK.sub(" ", reply["text"]))
                     and SAYS_YES.search(reply["text"]) and not trust.not_a_yes(reply["text"]))
        if (quote.clip or timed_yes) and source is not None and self.history[source] is not reply and (amount in numbers(quote.said) or whole(quote.said)):
            tries.append((self.history[source - 1].get("line", ""), self.history[source], [h["text"] for h in self.history[source + 1:] if h["who"] == "them"]))
        exact_total = self.total if self.total and self.total != amount else None
        known_parts = tuple(sorted(set(self._known_charge_amounts()) - {amount}))
        for question, h, later in tries:
            try:
                value = base if base and h is reply else whole(h["text"]) or amount
                et = exact_total if exact_total and exact_total != value else None
                kp = tuple(n for n in known_parts if n != value)
                if base and h is reply:
                    claim = f"the price is {base} rupees plus {amount - base} for the extras named, {amount} rupees in all"
                elif et is not None and et in numbers(h["text"]) and value not in numbers(h["text"]):
                    claim = f"the total is {et} rupees ({value} plus {et - value} extra)"
                else:
                    claim = f"the price is {value} rupees" + (f" for all {n}" if value != amount else " for one" if n else "")
                self.trust = await trust.check(self.client, claim, value, question, self._without_parts(h["text"], self._open_line()) if h is reply else h["text"], h["words"], h["clip"], later, known=kp, exact_total=et)
            except (KeyError, RuntimeError) as error:
                self.trust = trust.Check(trust.NOT_SURE, None, reasons=[f"the check did not run: {type(error).__name__}"])
            if self.trust.verdict == trust.SUPPORTED:
                break
        if self.trust.verdict != trust.SUPPORTED:
            self.board.withdraw(self.place.id)
        else:
            quote.agreed = self.agreed
        if quote.agreed and source is not None and (span := trust.find_span(whole(quote.said) or amount, self.history[source].get("words") or [])):
            self.trust.start, self.trust.end, self.trust.clip = *span, quote.clip       # where to press Play

    def _reply(self, heard: dict) -> tuple[str, str]:
        words = self._their_words()
        for_whom = FOR_WHOM.search(words)
        if self._asked_what_we_are(heard, words):
            return "", ""                       # already in self.truth
        if CONTACT.search(words):
            self.asked["no_address"] = self.asked.get("no_address", 0) + 1
            return self._fixed("no_address") if self.asked["no_address"] == 1 else ("", "")
        if heard["wants_booking_or_advance"] and not self.asked_for_booking:
            self.asked_for_booking = True
            return self._fixed("no_booking")
        if for_whom and not (heard["asked_us_something"] and self.may_say(heard["our_answer"] or "I", self.place.lang)):
            return self._fixed("for_who")
        if not heard["asked_us_something"]:
            return "", ""
        answer = (heard["our_answer"] or "").strip()
        english = answer if self.place.lang == "en-IN" else (heard["our_answer_in_english"] or "").strip()
        if self.may_say(answer, self.place.lang) and self.may_say(english, "en-IN"):
            if self.brief.when_in.get(self.place.lang) and answer.lower().strip(" .।") == self.brief.when.lower():
                answer = self.brief.when_in[self.place.lang]
            when, stems = self.brief.when, lambda text: {w[:3] for w in _content(text)}
            if when and stems(when) and stems(when) <= stems(english) and stems(english) <= stems(f"{when} {self.brief.want}"):
                answer, english = self.brief.when_in.get(self.place.lang) or answer, when     # "AC repair today" says more than they asked
            new = _content(english) - self.told_about
            if not new and not _is_question(words):
                return "", ""                   # they have heard this, and did not ask for it
            self.told_about |= new
            stop = "।" if self.place.lang in ("hi-IN", "bn-IN", "pa-IN", "od-IN") else "."
            answer = answer[:1].upper() + answer[1:]
            return tuple(t if t[-1:] in ".?!।" else t + s for t, s in ((answer, stop), (english[:1].upper() + english[1:], ".")))
        self.dropped.append(f"our_answer={answer}")
        if words and not _is_question(words) and "?" not in (heard["english"] or "") and not ASKS_TO_TELL.search(f"{words} {heard['english'] or ''}"):
            return "", ""                       # "come and talk first" asks nothing
        if words and self._open_line()["move"] == "covers" and self._yes_to_all(words)[0]:
            return "", ""                       # nor does a joke after the yes
        self.unanswered.append(next((h.get("en") or h["text"] for h in reversed(self.history) if h["who"] == "them"), ""))
        return self._fixed("dont_know")

    def _asked_what_we_are(self, heard: dict, words: str) -> bool:
        """Who or what is calling, or is it recorded? If the notes or the words say so, the one line with both answers is said."""
        if self._just_told() and not self._asks_again(words):
            return False
        return bool(heard["asks_who_is_calling"] or heard["asks_about_recording"] or ASKS_WHO.search(words) or self._asks_recorded(words))

    @staticmethod
    def _asks_again(words: str) -> bool:
        return bool(_is_question(words) or re.search(
            r"\b(?:are you|is this|is it|am i|do you|can you|did you|will you)\b.*"
            r"\b(?:robot|bot|ai|machine|human|person|record\w*)\b|क्या|నా\s*$", words, re.I))

    def _just_told(self) -> bool:
        if not self.history:
            return False
        last = self._open_line()
        return last["move"] == "ai_reason" or self._fixed("am_ai")[0] in last["text"]

    def _asks_recorded(self, words: str) -> bool:
        """"Fine, record it. What else?" right after we said so is no question about it."""
        return any(ASKS_RECORDED.search(part) and ("?" in part or not self._just_told()) for part in re.split(r"(?<=[.?!।])\s", words))

    def _who_we_are(self, heard: dict, words: str) -> tuple[str, str]:
        """Said before anything else in the next line. To "who is this for?" the name is the first part of the answer."""
        if not self._asked_what_we_are(heard, words):
            return "", ""
        truth = self._fixed("am_ai")
        return self._both(self._fixed("for_who"), truth) if FOR_WHOM.search(words) and not ASKS_RECORDED.search(words) else self._both(truth, self._fixed("for_who") if FOR_WHOM.search(words) else ("", ""))

    @staticmethod
    def _both(a: tuple[str, str], b: tuple[str, str]) -> tuple[str, str]:
        return tuple(f"{x} {y}".strip() for x, y in zip(a, b))

    def _allowed_words(self) -> set[str]:
        return set(re.findall(r"[A-Za-z]+", f"{self.brief.who} {self.brief.area} {self.place.name}"))

    def may_say(self, text: str, lang: str | None = None) -> bool:
        """The only free-written words we speak without showing them first must pass this."""
        return not SELF.search(text) and not tells_money(text) and unsafe(text, numbers(self.brief.told)) is None and (lang is None or right_language(text, lang, self._allowed_words()))

    # ---- choosing the next move ----------------------------------------

    def _open_line(self) -> dict:
        """The last thing we said that still wants an answer ("could you repeat?" does not count)."""
        return next(h for h in reversed(self.history) if h["who"] == "us" and h["move"] != "again")

    def _price_question(self) -> str | None:
        f, b = self.facts, self.brief
        moves = [("price", f.price is None and not (self.price_after_looking and self.asked.get("price")))]
        if f.price is not None:
            moves.append(("covers", len(self._unknown()) + len(self._usual_unknown()) > (0 if self._usual_unknown() else 1) and not self.asked.get("covers")))
            for i in b.must_include:
                c = f.covers[i.id]
                moves += [(f"item:{i.id}", c.state is None), (f"cost:{i.id}", c.state == "extra" and c.cost is None and c.percent is None)]
        unclear = [c for c in self.standing if not c.settled]
        power = [c for c in unclear if BY_USE.search(c.name)] if f.meter is None and "meter" in LINES[self.place.lang] else []
        moves += [("meter", bool(power) and not self.asked.get("meter")), ("charge_amount", len(unclear) > len(power) and not self.asked.get("charge_amount"))]
        return next((m for m, missing in moves if missing and self.asked.get(m, 0) < MAX_ASKS), None)

    def _details(self, lang: str) -> list[str]:
        """What they answered with a number, other than the price: how many days, how much deposit, by what time."""
        found = [(q.label, self.facts.answers.get(q.label)) for q in self.brief.questions]
        if not any(DEPOSIT.search(label) and answer for label, answer in found):       # they named it by themselves
            found += [("Deposit", f"₹{rupees(c.amount)}" if c.amount else self.facts.answers.get("Deposit")) for c in self.standing if c.deposit][:1]
        return [text for label, answer in found if answer and (text := detail_text(lang, label, answer))]

    def _check_details(self) -> bool:
        """Read them back once, before the price, so that a yes to the price is a yes to nothing else."""
        return not self.asked.get("details") and not self.asked.get("confirm") and bool(self._details(self.place.lang))

    def _questions(self, last_try: bool = False) -> list[str]:
        """What the user wants to know: one thing, or two that go together. `last_try`: a deposit they have not named yet."""
        if last_try:
            return [m for m in self._unanswered() if DEPOSIT.search(m) and self.asked[m] < MAX_ASKS + 1][:1]
        return self._worth_asking()[:1 if self.brief.find_out else 2]

    def _unanswered(self) -> list[str]:
        return [f"ask:{q.label}" for q in self.brief.questions if q.label not in self.facts.answers]

    def _worth_asking(self) -> list[str]:
        return [m for m in self._unanswered() if not self.asked.get(m) or m in self.paired | self.asked_back and self.asked[m] < MAX_ASKS]

    def _in_a_hurry(self) -> bool:
        """"I have other calls, be quick": then the offer comes first, and the questions after it."""
        return any(impatient(t) for h in self.history if h["who"] == "them" and not h.get("unclear") for t in (h.get("check") or h["text"], h.get("en") or ""))

    def _everyday(self) -> list[str]:
        """The questions about what living there costs and when to see it come before the bargaining: after five rounds of it many hang up."""
        everyday = {f"ask:{q.label}" for q in self.brief.questions if is_everyday(self.brief, q)}
        moves = sorted(self._worth_asking(), key=lambda m: m not in everyday)[:2]
        return moves if everyday & {*moves} else []

    def _react(self, move: str, was: int | None) -> tuple[str, str]:
        """The small word a person says before going on. It only comments on what they just told us."""
        now, b, words = self.so_far or self.facts.price, self.brief, self._their_words()
        self.reacted = None, ("", "")
        if self.facts.available is not True or self.whose:
            return "", ""
        came_down = was and now and now < was
        if self.reacted_at and self.place_turns - self.reacted_at < 2 and not (came_down and b.budget and now <= b.budget):
            return "", ""                       # nobody begins every sentence with "okay"
        if came_down:
            name = "held" if LAST_WORD.search(words) else "good" if b.budget and now <= b.budget else "down"
        elif move in HAGGLE:
            return "", ""
        elif b.budget and self.facts.price and not self.bargained and not self.asked.get("high") and self.facts.price > b.budget * 1.05:
            name = "high"
            self.asked["high"] = 1
        elif move.startswith("ask:"):
            name = "ok"
        else:
            return "", ""
        self.reacted_at = self.place_turns
        pick = self.style + self.place_turns
        self.reacted = name, tuple(line(g, name, pick, self.place.lang if g == "en-IN" else None, theirs=f"₹{rupees(now)}" if now else "") for g in (self.place.lang, "en-IN"))
        return self.reacted[1]

    def _next(self, prefix: tuple[str, str]) -> Say:
        if self.nudges and self.facts.available and not self.muddled and not self.raise_to and not self.read_back_unanswered:
            note, card = self.nudges.pop(0)
            card |= dict(state="asked" if note["kind"] == "ask" else "said", turn=self.place_turns)
            if note["kind"] == "ask":
                self._add_question(note)
                return self._say(f"ask:{note['label']}", prefix=("", "") if self.reaction else prefix)
            self.brief = replace(self.brief, about=f"{self.brief.about} {note['say']['en-IN']}".strip())       # they may ask about it later
            self._new_forms()
            prefix = self._both(("", "") if self.reaction else prefix, tuple(note["say"][g] for g in (self.place.lang, "en-IN")))
            self.reaction = False
        return self._go_on(prefix)

    def _add_question(self, note: dict) -> None:
        """Their answer is noted like the answer to any other question."""
        new = Question(note["label"], note["answer"], note["say"])
        self.brief = replace(self.brief, questions=[*(q for q in self.brief.questions if q.label != new.label), new])
        self.facts.answers.pop(new.label, None)
        self.asked.pop(f"ask:{new.label}", None)
        self._new_forms()

    def _new_forms(self) -> None:
        self.schema, self.prompt = heard_schema(self.brief), listen_prompt(self.brief, self.place.lang)

    def _go_on(self, prefix: tuple[str, str]) -> Say:
        f, b = self.facts, self.brief
        if f.available is None and self.asked.get("available", 0) < MAX_ASKS:
            return self._say("available", prefix=prefix)
        if not f.available:
            self.outcome = "not available" if f.available is False else "would not say"
            self.board.withdraw(self.place.id)
            return self._say("bye_none", prefix=prefix, done=True)
        if b.ask_price and b.bargain and b.budget and not self.price_is_clear and not self.muddled and self.asked_our_offer and (f.price or self.asked.get("you_first", 0) > 1) and not self.offer \
                and (amount := self._allowed_offer(rounded(b.budget * 0.75))) and amount < (f.price or amount + 1):
            self.offer = amount                  # they want our amount before they name theirs: the same one we would have begun with
            self.bargained.append("counter")
            return self._say("counter", amount=amount, covers=tuple(sorted(i.id for i in b.must_include)), prefix=prefix)
        if self.whose:
            if self.asked.get("for_one", 0) < MAX_ASKS:
                return self._say("for_one", amount=f.price, prefix=prefix)
            self.outcome = "would not say if it is for one or for all"
            return self._bye(prefix)
        if self.clashes and not self.raise_to and not self.muddled:
            nxt = self.clashes.pop(0)
            entry = next((c for c in self.facts.changed if c["key"] == nxt), None)
            if not (entry and entry.get("same_turn") and (self._in_a_hurry() or self.asked.get(f"changed:{nxt}"))):
                if entry and entry.get("same_turn") and nxt.startswith("answer:"):
                    q_label = nxt.partition(":")[2]
                    self.asked[f"ask:{q_label}"] = max(self.asked.get(f"ask:{q_label}", 0), MAX_ASKS)
                return self._say(f"changed:{nxt}", prefix=("", "") if self.reaction else prefix)
        if b.ask_price and not self.muddled and (first := self._price_question()):
            return self._say(first, prefix=prefix)
        if b.ask_price and self.muddled and self.asked.get("all_in", 0) < 2 * MAX_ASKS and ["" if h.get("got_on") else h["move"] for h in self.history if h["who"] == "us"][-MAX_ASKS:] != ["all_in"] * MAX_ASKS:
            bare, self.bare = self.bare, None
            if not bare or bare != f.price or self.place.lang not in IS_IT_ALL:
                return self._say("all_in", prefix=prefix)
            say = self._say("all_in", amount=bare, prefix=prefix)
            self.last_amount = None              # it is their amount, and no offer of ours
            self.history[-1] |= dict(is_it_all=bare) | (dict(others=self.others) if self.others else {})
            return say
        haggle = b.ask_price and b.bargain and self.price_is_clear
        if self.raise_to:
            say = self._say("went_up", amount=self.raise_to, prefix=("", "") if self.reaction else prefix)
            self.raise_to = None
            self.last_amount = None              # a yes here is not a yes to an offer of ours
            return say
        if haggle and not self.asked_our_offer and not self.bargained and self.asked.get("everyday", 0) < MAX_ASKS and not self._in_a_hurry() and (moves := self._everyday()):
            self.asked["everyday"] = self.asked.get("everyday", 0) + 1
            return self._say(*moves, prefix=prefix)
        if (haggle and not self.asked_our_offer and not self.bargained and not self._in_a_hurry()
                and not self.board.rival_below(self.place.id, self.so_far, self.covers)
                and (moves := self._questions())):
            return self._say(*moves, prefix=prefix)
        if haggle and (not STYLES[self.style].asks_first or self.asked_our_offer) and (say := self._bargain(prefix)):
            return say
        if self.left:
            return self._leave(prefix)
        if moves := self._questions():
            return self._say(*moves, prefix=prefix)
        if not b.ask_price and not b.find_out and self._check_details():
            return self._say("details", prefix=prefix)
        if not b.ask_price:
            self.outcome = "answered"
            return self._bye(prefix)
        if not self.price_is_clear:
            self.outcome = "would not give a price" if f.price is None else "would not say what it covers"
            return self._bye(prefix)
        if haggle and (say := self._bargain(prefix)):
            return say
        if self.left:
            return self._leave(prefix)
        if haggle and self.too_high:            # whatever they said yes to: with all that stands it is over the limit
            waive = any(c.clear and not THE_DEPOSIT.fullmatch(c.name) for c in self.standing) and "waive" not in self.bargained
            if "walk_over" in self.bargained:
                return self._leave(prefix)
            self.bargained.append("waive" if waive else "walk_over")
            return self._say(self.bargained[-1], prefix=prefix)
        if not self.asked.get("confirm") and (moves := self._questions(last_try=True)):
            return self._say(*moves, prefix=prefix)
        if self._check_details():
            return self._say("details", prefix=prefix)
        if self._must_read_back():
            if (haggle and not self.asked.get("confirm") and not self.late_rival and not self.accepted_offer
                    and not self.no_more and self.last_words < 2 and not any(m.startswith("walk") for m in self.bargained)
                    and (push := self._name_a_rival(self.so_far, late=True))):
                self.late_rival = self.stopped_haggling = True
                return self._send_push(prefix, *push)
            return self._read_back(prefix)
        self.outcome = "price agreed" if self.agreed else NOT_ALL_KNOWN if self._firm_now() and self.price_is_clear and not self.total else "price not fixed"
        return self._bye(prefix)

    def _bye(self, prefix: tuple[str, str]) -> Say:
        return self._say(self._why_not("bye"), prefix=("", "") if self.reaction else prefix, done=True)

    def finish(self) -> Say:
        """End cleanly with one goodbye when the turn limit is reached."""
        if self.said_bye:
            return Say("", "done", done=True)
        if self.outcome == "in progress":
            self.outcome = "price not fixed" if self.brief.ask_price else "answered"
        return self._bye(("", ""))

    def _why_not(self, plain: str) -> str:
        """A true reason when it is their price that ends it, unless we have just given one. It names no amount."""
        high = self.facts.available and self.outcome != "price agreed" and self.amount and self.too_much(self.so_far or self.amount)
        return plain if not high else "left" if any(m.startswith("walk") for m in self.bargained) else "too_high"

    def _leave(self, prefix: tuple[str, str]) -> Say:
        self.outcome = "too high, so we left it"
        self.board.withdraw(self.place.id)
        return self._say(self._why_not("left"), prefix=("", "") if self.reaction else prefix, done=True)

    def _read_back(self, prefix: tuple[str, str]) -> Say:
        self.confirmed = self.terms
        short_total = self.reconfirm_total
        self.reconfirm_total = None
        if short_total and short_total == self.total:
            say = self._say("confirm", amount=short_total, prefix=prefix)
            self.history[-1] |= dict(in_parts=False, terms=[self.amount, self.facts.other_charges],
                                     price_only=self._words(self.place.lang, "confirm", short_total, self.covers, plain=True))
            return say
        say = self._say("confirm", amount=self.amount, prefix=prefix)
        price_amount = self.total if self._single_total_extras() else self.amount
        self.history[-1] |= dict(in_parts=bool(self.has_extras and numbers(say.text) >= {self.facts.price, self.amount}), terms=[self.amount, self.facts.other_charges],       # which price their next words are about
                                 price_only=self._words(self.place.lang, "confirm", price_amount, self.covers, plain=True))
        return say

    def _must_read_back(self) -> bool:
        """Always read the price back, even if it sounded firm. Once more if they corrected it, or said something else instead of answering."""
        return not self.asked.get("confirm") or (self.asked["confirm"] == 1 and (self.terms != self.confirmed or self.read_back_unanswered or self._open_line()["move"] in ("went_up", "for_one") or self._open_line()["move"].startswith("changed:") and not self._firm_now()))

    def _firm_now(self) -> bool:
        latest = self.board.latest(self.place.id)
        return bool(latest and latest.firm)

    def _would_agree(self) -> bool:
        return (self.facts.available is True and self.price_is_clear and all_clear(self.standing) and self._firm_now()
                and self._open_line()["move"] == "confirm" and self.terms == self.confirmed
                and not trust.not_a_yes(self._their_words()))

    def _bargain(self, prefix: tuple[str, str]) -> Say | None:
        """The next thing to try, or None when it is time to stop. We start low and go up only after they have come down.
        Every push brings something new: an amount, a reason, another place's real price. Then one extra instead of a lower price."""
        still_open = self.asked_our_offer and self.offer and self.offer < self.amount       # they ask what we would give
        if self.late_rival or self.stopped_haggling and not still_open or self.no_more or self.asked.get("confirm") or self.left:
            return None
        move, amount, rival = self._next_push()
        if move is None:
            self.stopped_haggling = True
            return None
        return self._send_push(prefix, move, amount, rival)

    def _send_push(self, prefix: tuple[str, str], move: str, amount: int | None, rival: Quote | None) -> Say:
        self.bargained.append(move)
        if move in OFFERS:
            if amount != self.offer:
                self.offer_total = self.so_far
            self.offer = amount
        if self.reaction and move.partition(":")[0] in ("climb", "include", "ease", "waive", "went_up"):
            prefix = "", ""                     # these begin with an "alright" of their own
        fresh, self.offered_at = self.so_far != self.offered_at, self.so_far
        if self.has_extras and self.covers and amount and fresh and not self.asked.get("your_total"):
            self.asked["your_total"] = 1
            ours = [self._words(lang, "your_total", self.amount, self.covers, separate=self.separate) for lang in (self.place.lang, "en-IN")]
            prefix = tuple(f"{p} {o}".strip() for p, o in zip(prefix, ours))
        say = self._say(move, amount=amount, prefix=prefix, rival=rival)
        if say.rival:      # kept so the page can play both sides of the bargain
            self.last_rival = rival
            self.told.add(rival.amount)
            self.history[-1] |= dict(rival=dict(name=rival.place_name, amount=rival.amount, separate=[dict(zip(("name", "amount", "per"), x)) for x in rival.separate], said=rival.said, clip=rival.clip), ours=self.so_far, turn=self.place_turns)
        return say

    def _next_push(self) -> tuple[str | None, int | None, Quote | None]:
        move, amount, rival = self._pick_push()
        if move not in OFFERS:
            return move, amount, rival
        if amount := self._allowed_offer(amount):
            return move, amount, rival
        if any(c.clear and not THE_DEPOSIT.fullmatch(c.name) for c in self.facts.charges or ()) and "waive" not in self.bargained:
            return "waive", None, None
        return ("push", None, None) if self.bargained.count("push") < 2 and self.refused < 2 else (None, None, None)

    def _allowed_offer(self, amount: int) -> int | None:
        """Every amount of ours goes through here as it is spoken: with the charges that stand it is never over the target or the limit.
        None if only a silly amount is left."""
        beside, target = self._beside(amount), self.brief.budget
        if beside is None:
            return None
        if target and amount + beside > target:
            amount = rounded(max(1, target - beside))
        while amount > 1 and self.too_much(amount + beside):
            amount = rounded(amount * 0.8)
        ok = not self.too_much(amount + beside) and amount + beside <= (target or self.so_far or amount)
        return amount if ok and amount >= (self.amount or 0) * min(1 / 3, 0.9 * (first_share(self.brief) or 1)) else None

    def _pick_push(self) -> tuple[str | None, int | None, Quote | None]:
        """Prices are compared in full, with every charge that still stands. An amount we offer is for the price beside those charges."""
        done, style, all_in, beside = self.bargained, STYLES[self.style], self.so_far, self.extra
        b = replace(self.brief, budget=max(1, self.brief.budget - beside)) if self.brief.budget else self.brief
        too_much = lambda amount: self.too_much(amount + beside)
        dropped = self.offer_total is not None and all_in < self.offer_total
        self.offer_total = self.offer_total or all_in       # we named ours before they named a price
        if "walk" in (m.partition("_")[0] for m in done):       # we were leaving. A lower price keeps us, and we say what would do if they ask
            if self.asked_our_offer and self.offer and b.budget and self.offer < b.budget < self.amount:
                return ("climb", b.budget, None) if dropped else ("counter", self.offer, None)
            self.left = self.refused > 0
            return None, None, None
        if self.offer and self.amount <= self.offer and not self.too_high:
            return None, None, None
        if self.last_words and b.budget and self.amount <= b.budget and not self.too_much(all_in):
            return None, None, None             # low enough for the user, and they say it is final: nothing to risk the call for
        if self.last_words > 1:                 # said twice that this is final: nobody asks a third time
            return ("walk_over" if self.too_much(all_in) else None), None, None
        too_dear = bool(b.budget and self.amount > b.budget)
        if self.last_words and too_dear and done and not self.insisted:        # "final", but more than the user wants to pay: once more, and not a rupee higher
            self.insisted = True
            if push := self._name_a_rival(all_in, again=True) or self._name_a_rival(all_in):
                return push
            if b.reason and "reason" not in done and not style.reason_first:
                return "reason", None, None
            return ("counter", self.offer, None) if self.offer and "push" in done else ("push", None, None)
        if b.count and "group" not in done and "group" in LINES[self.place.lang] and not self.asked_our_offer:
            return "group", None, None
        rounds = sum(m in ("counter", "climb", "push", "reason", *RIVALS, "budget") for m in done)
        if set(done) <= {"group"}:
            offer = first_offer(b, self.amount, too_much)
            return ("counter", offer, None) if offer else ("push", None, None)
        if self.asked_our_offer and self.offer and done.count("counter") < 3:
            return "counter", self.offer, None
        if self.refused and (push := self._name_a_rival(all_in, again=True)):        # they heard another place's price and did not move. It still stands, so once more
            return push
        if rounds < style.rounds and self.refused < 2:
            if push := self._name_a_rival(all_in):
                return push
            if dropped and not self.refused and self.offer and (offer := next_offer(b, self.offer, self.amount, self.first_ask, too_much, 0.65 if self.annoyed else 0.4)):
                if offer < min([self.facts.price, *(n - beside for n in self.told)]):      # nobody offers more than what they, or another place, just asked
                    return "climb", offer, None
                if self.told and "push" not in done:
                    return "push", None, None
            if not (b.budget and self.amount <= b.budget):       # still too much, and no room to offer more
                if b.reason and "reason" not in done and not style.reason_first:
                    return "reason", None, None
                if "push" not in done:
                    return "push", None, None
        if self.refused and not {"include", "waive", "ease"} & {m.partition(":")[0] for m in done}:
            eased = next((q for q in b.questions if self.place.lang in q.less and numbers(self.facts.answers.get(q.label, ""))), None)
            if any(c.clear and not THE_DEPOSIT.fullmatch(c.name) for c in self.facts.charges or ()):       # a deposit comes back, nobody drops it
                return "waive", None, None
            if eased:
                return f"ease:{eased.label}", None, None
            if sweetener(b) and not self._has_sweetener():
                return "include", None, None
        if self.refused and too_dear and self.offer and not self.insisted and not {"why_not", "own_why_not"} & set(done):
            self.insisted = True
            return "counter", self.offer, None
        if self.refused and (why := self._why_leave()):
            return why, None, None
        return None, None, None

    def _name_a_rival(self, all_in: int, again: bool = False, late: bool = False) -> tuple[str, int, Quote] | None:
        """Another place's price for the same things, or the quote the user already has, each in its own words. `again`: one they have heard."""
        lines, names = LINES[self.place.lang], ("why_not", "own_why_not") if again else ("rival", "own_quote")
        rival = self.board.rival_below(self.place.id, all_in, self.covers, () if names[1] in lines and not late else (OWN,),
                                       skip=frozenset() if again else self.told)
        if late:
            return ("rival", rival.amount, rival) if rival else None
        if again and rival is not self.last_rival:
            return None
        move = rival and names[rival.place_id == OWN]
        if not rival or move not in lines or (rival.amount in self.told) != again or self.bargained.count(move) >= (1 if again else 2) or not again and all_in - rival.amount < 0.03 * all_in:
            move, rival = self.mention if self.mention and not again else (None, None)
            if not move or move not in lines or rival.amount in self.told or self.bargained.count(move) or all_in - rival.amount < 0.03 * all_in:
                return None
        return move, rival.amount, rival

    def _why_leave(self) -> str | None:
        """Only for a true reason: it is over the limit, or another place gives the same for no more."""
        if self.too_much(self.so_far):
            return "walk_over"
        other = self.board.as_good(self.place.id, self.so_far, self.covers, self.separate)
        if not other:
            return None
        self.board.leaving.add(self.place.id)
        self.board.relied_on.add(other.place_id)
        return "walk_less" if other.amount < self.so_far else "walk_same"

    def they_hung_up(self) -> None:
        """What we were about to say was never said."""
        if self.history and self.history[-1]["who"] == "us":
            self.history.pop()
        if self.outcome not in ("price agreed", "answered", "asked us to stop", NO_AI):
            self.outcome = "they hung up"
            self.board.withdraw(self.place.id)

    def summary(self) -> dict:
        latest = self.board.latest(self.place.id)
        first = next((q for q in self.board.quotes if q.place_id == self.place.id), None)
        return dict(place=asdict(self.place), outcome=self.outcome, facts=asdict(self.facts), amount=self.amount,
                    covers=list(self.covers), covers_all=self.covers_all, clear=self.price_is_clear,
                    firm=self.outcome == "price agreed", extra=self.extra, not_counted=[c.beside(self.brief.per) for c in (*self.reckon().left_out, *self.separate)] if self.amount else [], separate=[asdict(c) | dict(text=c.text(self.brief.per)) for c in self.separate] if self.amount else [], extra_text=shown_total(self.standing, self.brief.per, self.amount),
                    charges_clear=all_clear(self.standing), first_amount=self.first_total or (first.amount if first else None),
                    quote=asdict(latest) if latest else None, trust=asdict(self.trust) if self.trust else None,
                    history=self.history, dropped=self.dropped, unanswered=self.unanswered, news=self.news, learned=self.learned)
