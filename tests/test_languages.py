"""The eight newer languages, and changing language in the middle of a call."""
import asyncio
import json
import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from caller.agent import Call, Place
from caller.board import Board
from caller.brief import in_language
from caller.examples import AC, PG
from caller.lines import LANGUAGES, LINES, NEW, VOICES
from caller.spoken import aloud, in_digits
from caller.switch import SCRIPTS, Switch, language_of, likely, right_language
from tests.test_calls import Fake, settled

SAVED = json.loads((Path(__file__).parent / "languages.json").read_text())       # what the model wrote once, for both examples
BRIEFS = {e.id: e.brief for e in (PG, AC)}


def in_(brief_id: str, lang: str, brief=None):
    b, own = brief or BRIEFS[brief_id], SAVED[f"{brief_id}:{lang}"]
    return replace(b, want_in=b.want_in | {lang: own["want"]}, area_in=b.area_in | {lang: own["area"]}, first_ask=b.first_ask | ({lang: own["first"]} if own["first"] else {}),
                   reason=b.reason | ({lang: own["reason"]} if own["reason"] else {}), must_include=[replace(i, say=i.say | {lang: s}) for i, s in zip(b.must_include, own["must"])],
                   questions=[replace(q, ask=q.ask | {lang: s}) for q, s in zip(b.questions, own["ask"])])


async def translate(brief, lang):
    return in_("pg", lang, brief) if lang in NEW else brief


def pg(lang, *notes, **kw):
    brief = BRIEFS["pg"] if lang not in NEW else in_("pg", lang)
    c = Call(Fake(*notes), brief, Place("a", "A PG", lang), Board(), practice=True, translate=translate, **kw)
    c.start()
    return c


def hear(c, words, *tongue):
    return asyncio.run(c.hear(words, tongue=tongue or (None, None)))


def letters(lang):
    return SCRIPTS["hi-IN" if lang == "mr-IN" else lang]


# ---- the fixed lines ----

@pytest.mark.parametrize("lang", NEW)
@pytest.mark.parametrize("kind", ["pg", "ac"])
def test_every_line_is_filled_and_in_its_own_letters(lang, kind):
    brief = in_(kind, lang)
    c = Call(Fake(), brief, Place("a", "A", lang), Board())
    ids = [i.id for i in brief.must_include]
    others = [letters(g) for g in SCRIPTS if letters(g) != letters(lang)]
    for move in [*LINES[lang], *(f"{m}:{i}" for m in ("item", "cost") for i in ids), *(f"ask:{q.label}" for q in brief.questions)]:
        if move in ("item", "cost", "ease", "confirm_extra", "either"):
            continue
        for covers in ((), tuple(ids)):
            text = c._words(lang, move, 2300, covers, 0)
            assert text and not re.search(r"[{}]|, ,|,\.|  | [,.?]", text), (move, text)
            assert not any(re.search(f"[{o}]", text) for o in others), (move, text)
            assert "2300" not in aloud(text, lang, brief.per).replace(",", "")
    first = c.start().text
    assert "AI" in first and "record" in first


@pytest.mark.parametrize("lang", NEW)
def test_who_is_calling_gets_the_true_answer(lang):
    for line in (LINES[lang]["am_ai"], LINES[lang]["ai_reason"]):
        assert "AI" in line and "record" in line
    c = pg(lang, dict(available="yes", asked_us_something=True, our_answer="I am the customer, a real person", english="Yes there is. Who is this?"))
    assert "AI assistant" in hear(c, "Who is this?").text


@pytest.mark.parametrize("lang", list(LANGUAGES))
def test_every_language_has_a_voice(lang):
    assert VOICES[lang].split("_")[1] in (lang[:2], "enhi", "or") and lang in LINES


# ---- amounts ----

@pytest.mark.parametrize("lang", [*NEW, "te-IN"])
def test_amounts_in_words_become_digits_again(lang):
    for n in (500, 1500, 2300, 6000, 7000, 7500, 8000, 8500, 9000, 12000, 15500, 20000):
        said = aloud(f"₹{n:,}", lang, "job")
        assert str(n) in in_digits(said, lang), (n, said)


def test_amounts_half_in_words():
    for text, lang, n in (("7 ஆயிரம்", "ta-IN", 7000), ("8 ஆயிரத்து 500 ரூபாய்", "ta-IN", 8500), ("7.5 হাজার", "bn-IN", 7500), ("9 ಸಾವಿರ", "kn-IN", 9000), ("8 हजार 500", "mr-IN", 8500), ("7 ਹਜ਼ਾਰ", "pa-IN", 7000)):
        assert str(n) in in_digits(text, lang), text


# ---- which language ----

def test_a_stray_word_changes_nothing():
    s = Switch("hi-IN")
    for words in ("okay", "hello", "Hello, hello", "ok sir", "ஹலோ"):
        assert s.hear(words, "en-IN", 0.99) is None
        s.leaning = None


def test_one_sure_sentence_or_two_short_ones_change_it():
    assert Switch("hi-IN").hear("ஆமா, ரூம் காலியா இருக்கு, எப்போ வரீங்க?", "ta-IN", 0.95) == "ta-IN"
    s = Switch("hi-IN")
    assert s.hear("இருக்கு, சொல்லுங்க", "ta-IN", 0.6) is None and s.hear("ஒன்பதாயிரம் ரூபாய்", "ta-IN", 0.6) == "ta-IN"


def test_asking_for_a_language_changes_it_at_once():
    assert Switch("hi-IN").hear("Tamil mein boliye", "hi-IN", 0.9) == "ta-IN"
    assert Switch("hi-IN").hear("मुझे हिंदी नहीं आती") is None


def test_hindi_and_marathi_share_letters():
    assert language_of("रूम आहे", "mr-IN", "hi-IN") == "mr-IN" and language_of("रूम है", None, "hi-IN") == "hi-IN"


def test_the_area_only_picks_the_first_language():
    assert (likely("Velachery, Chennai"), likely("Ameerpet"), likely("Koramangala"), likely("Laxmi Nagar")) == ("ta-IN", "te-IN", "kn-IN", "hi-IN")


# ---- a call that changes from Hindi to Tamil ----

PRICE = "ஆமா இருக்கு, மாசம் ஒன்பதாயிரம் ரூபாய் சாப்பாடு சேர்த்து"
GLOSS = "Yes there is, 9000 rupees a month including food"


def test_hindi_to_tamil_in_the_middle_reads_the_price_back():
    c = pg("hi-IN", dict(available="yes", english="Yes, there is one."), dict(available="yes", price=9000, item_1="included", english=GLOSS))
    settled(c)
    hear(c, "हाँ, खाली है।", "hi-IN", 0.95)
    assert c.place.lang == "hi-IN"
    say = hear(c, PRICE, "ta-IN", 0.95)
    assert c.switched and c.place.lang == "ta-IN"
    assert re.search(f"[{letters('ta-IN')}]", say.text) and not re.search(f"[{letters('hi-IN')}]", say.text), say.text
    assert "9,000" in say.text and not c.board.latest("a").firm, say


def test_a_translation_that_fails_keeps_the_old_language():
    async def broken(brief, lang):
        raise RuntimeError("no")
    c = pg("hi-IN", dict(available="yes", price=9000, item_1="included", english=GLOSS))
    c.translate = broken
    say = hear(c, PRICE, "ta-IN", 0.95)
    assert c.place.lang == "hi-IN" and not c.switched and re.search(f"[{letters('hi-IN')}]", say.text)


def test_the_brief_in_another_language_keeps_every_number():
    own = SAVED["ac:ta-IN"]
    class Model:
        def __init__(self, **wrong): self.wrong = wrong
        async def chat(self, *a, **k):
            return json.dumps(dict(want=own["want"], area=own["area"], thing_1=own["must"][0], thing_2=own["must"][1], question_1=own["ask"][0], question_2=own["ask"][1]) | self.wrong, ensure_ascii=False)
    good = asyncio.run(in_language(Model(), BRIEFS["ac"], "ta-IN"))
    assert good.questions[0].ask["ta-IN"] == own["ask"][0] and good.want_in["hi-IN"] == BRIEFS["ac"].want_in["hi-IN"]
    odd = asyncio.run(in_language(Model(question_1="2500 ரூபாய்க்கு வர முடியுமா?"), BRIEFS["ac"], "ta-IN"))
    assert odd.questions[0].ask["ta-IN"] == BRIEFS["ac"].questions[0].ask["en-IN"], "an amount nobody gave is not asked about"


# ---- found in practice calls in the newer languages ----

def test_nobody_can_come_for_so_little_is_about_the_price():
    c = pg("en-IN", dict(available="yes", price=9000, item_1="included"), dict(available="no"))
    settled(c)
    c.facts.answers = {q.label: "yes" for q in c.brief.questions}
    hear(c, "Yes, 9000 with food")
    say = hear(c, "5500? What a joke. No one can come here for so little, go away!")
    assert not say.done and c.facts.available is True


def test_a_joke_about_robots_is_no_refusal():
    c = pg("en-IN", dict(refuses_ai=True), dict(available="yes", refuses_ai=True))
    check = c.client.decide

    async def decide(state, questions):
        return {"refuses": {"probabilities": {"refuses": 0.1}}} if "refuses" in questions else await check(state, questions)
    c.client.decide = decide
    assert hear(c, "Are you a machine?").move == "ai_reason"
    assert not hear(c, "Yes, one bed is free. But is Rahul a real person, or a robot like that?").done


def test_record_it_is_not_a_question_about_recording():
    c = pg("en-IN", dict(refuses_ai=True), dict(available="yes"))
    hear(c, "An AI? Put a person on")
    assert "assistant" not in hear(c, "Okay okay, record it, no problem. Yes, a bed is free.").text


def test_a_date_or_a_time_is_no_short_price():
    from caller.spoken import in_full
    for words in ("5 तारखेपासून मिळेल", "રાત્રે 10 વાગ્યે ગેટ બંધ", "ರಾತ್ರಿ 9 ಗಂಟೆ", "रात्री 10 वाजता", "রাত 10-টায় gate বন্ধ"):
        assert in_full(words, 8500) == words
    assert "8000" in in_full("8 कर दो", 8500)


def test_marathi_is_known_from_its_words_and_tamil_in_english_letters_is_not_english():
    assert language_of("हो, एक bed free आहे. पण तुम्ही कोण बोलताय?", None, "hi-IN") == "mr-IN"
    assert language_of("हाँ, एक bed खाली है और खाना भी है", None, "mr-IN") == "hi-IN"
    assert language_of("Aama, oru bed empty-ah iruku", None, "hi-IN") is None
    assert language_of("Yes, one bed is free for you", None, "hi-IN") == "en-IN"


def test_tamil_in_english_letters_twice_changes_to_tamil():
    c = pg("hi-IN", dict(available="yes", english="Yes, tell me."), dict(price=9000, english="There is, 9000 a month."))
    check = c.client.decide

    async def decide(state, questions):
        return {"language": {"probabilities": {"ta-IN": 0.97, "hi-IN": 0.02}}} if "language" in questions else await check(state, questions)
    c.client.decide = decide
    hear(c, "Hello, sollunga.", "en-IN", None)
    assert c.place.lang == "hi-IN"
    assert "9,000" in hear(c, "Irukku maasam 9000.", "en-IN", None).text and c.place.lang == "ta-IN"


def test_one_misheard_word_does_not_change_it():
    assert Switch("ta-IN").hear("Sorry okay, 2100 K.U.P.N.Dalam address అనుపుంగా.", "te-IN", 0.9) is None


def test_a_last_price_with_a_threat_to_hang_up_is_no_request_never_to_call():
    c = pg("en-IN", dict(available="yes", price=9000, item_1="included"), dict(price=7700, wants_no_calls=True))
    settled(c)
    hear(c, "Yes, 9000 with food")
    asyncio.run(c.hear("Oh you will finish me", mixed=True))
    assert hear(c, "Listen, 7700 is my last. Ask for less and I will hang up the phone.").move != "bye_stop"


def test_every_caption_has_what_the_line_has():
    from caller.agent import line
    for lang in ("hi-IN", "te-IN", *NEW):
        for name, own in LINES[lang].items():
            many = own if isinstance(own, list) else [own]
            for pick, text in enumerate(many):
                marks = {k: f"<{k}>" for k in ("want", "in_area", "can_you", "who", "how_much", "item", "charge_per", "reason", "price", "covers", "amount", "extra", "before", "theirs", "less", "details", "many", "each", "count", "thing", "after")}
                said, shown = line(lang, name, pick, **marks), line("en-IN", name, pick, lang, **marks)
                found = [set(re.findall(r"<(\w+)>", t.lower().replace("<amount>", "<price>"))) for t in (said, shown)]
                assert found[0] == found[1], (lang, name, said, shown)


def test_a_line_carries_the_language_it_was_said_in():
    from caller.search import Search
    s = Search("x", {})
    s.rounds.append(dict(id="r", calls={"a": dict(lang="hi-IN", state="live", lines=[], partial="")}, done=False, results=[], quotes={}, facts={}))
    s.hunt = SimpleNamespace(calls={})
    s._event(dict(type="line", place="a", n=0, who="us", text="हैलो", lang="hi-IN"))
    s._event(dict(type="line", place="a", n=1, who="them", text="ஆமா", lang="hi-IN"))
    s._event(dict(type="language", place="a", n=1, lang="ta-IN"))
    assert [x["lang"] for x in s.rounds[0]["calls"]["a"]["lines"]] == ["hi-IN", "ta-IN"]


def test_labels_for_questions():
    from caller.brief import _named
    assert _named("Night curfew", "By what time do I have to be back at night?") == "Night curfew"
    assert _named("How late is it?", "By what time back at night?") == _named(None, "By what time back at night?")


# ---- numbers other than the price are read back too: they are misheard as easily ----

def details_call(*more):
    c = pg("en-IN", dict(available="yes", price=7000, item_1="included", answer_1="8500", answer_2="separate", answer_3="10 pm", other_charges="none"), *more)
    c.facts.usual = dict.fromkeys(c.facts.usual, "included")
    return c, hear(c, "Yes. 7000 with food, nothing extra. Deposit 8500, electricity separate, gate closes at 10 pm")


def test_the_numbers_they_were_asked_for_are_read_back_before_the_price():
    c, say = details_call(dict(answer_1="6500"), dict())
    while say.move != "details" and not say.done:
        say = hear(c, "7000 is the last price")
    assert say.move == "details" and "deposit ₹8,500" in say.text and "10 pm" in say.text
    price = c.facts.price
    c.client.notes = [dict(answer_1="6500")]
    say = hear(c, "No, the deposit is 6500")
    assert say.move == "confirm" and c.facts.answers["Deposit"] == "6500" and c.facts.price == price


def test_a_number_is_said_the_way_people_say_it():
    from caller.lines import detail_text
    assert detail_text("hi-IN", "Warranty", "60 days on the gas") == "warranty 60 दिन"
    assert detail_text("en-IN", "Coming today", "by 5:30 pm") == "coming today 5:30 pm"
    assert detail_text("en-IN", "Deposit", "₹8,500") == "deposit ₹8,500"
    for answer in ("separate", "7 to 8 days", "depends"):
        assert detail_text("en-IN", "Warranty", answer) is None


@pytest.mark.parametrize("lang", NEW)
def test_a_firm_owner_with_a_deposit_does_not_break_the_call(lang):
    """Once broke a Kannada call: the line that asks for a lower deposit exists in three languages only."""
    note = dict(available="yes", price=8000, item_1="included", answer_1="8500", answer_2="separate", answer_3="10 pm", other_charges="none")
    c = pg(lang, *[note] * 14)
    c.facts.usual = dict.fromkeys(c.facts.usual, "included")
    for _ in range(14):
        if (say := hear(c, "8000 final, food included, deposit 8500, electricity separate, 10 pm")).done:
            break
    assert say.done


def test_our_own_offer_is_not_what_the_food_costs():
    c = pg("en-IN", dict(available="yes", price=9000, item_1="included"), dict(price=8500, item_1="extra", item_1_cost=5500))
    settled(c)
    c.facts.answers = {q.label: "yes" for q in c.brief.questions}
    assert "5,500" in hear(c, "Yes, 9000 with food").text
    say = hear(c, "For my wife's cooking 5500 is too little, give 8500")
    assert say.move != "all_in" and c.facts.price == 8500 and c.facts.covers["food"].state == "included"


def test_no_line_assumes_who_is_on_the_phone():
    import re
    from caller.lines import LINES
    said = str({g: LINES[g] for g in ("hi-IN", "te-IN", "en-IN")})
    assert not re.search(r"भैया|भाई|साहब|सर(?![\u0900-\u097f])|दोगे|करोगे|సార్|అన్నయ్య|అన్న(?![\u0c00-\u0c7f])|బాబు|\bsir\b|\bbhaiya\b|\bbrother\b", said, re.I)


@pytest.mark.parametrize("lang", list(LANGUAGES))
def test_every_fixed_line_in_every_language_is_in_that_language(lang):
    brief = BRIEFS["pg"] if lang not in NEW else in_("pg", lang)
    c = Call(Fake(), replace(brief, count=3), Place("a", "A PG", lang), Board())
    ids = tuple(i.id for i in brief.must_include)
    for move, own in LINES[lang].items():
        if move in ("item", "cost", "ease", "confirm_extra", "changed", "details", "went_up", "either"):
            continue
        for pick in range(len(own) if isinstance(own, list) else 1):
            text = c._words(lang, move, 7500, ids, pick)
            assert right_language(text, lang), (lang, move, pick, text)


@pytest.mark.parametrize("lang", list(LANGUAGES))
def test_wrong_language_model_text_falls_back_to_the_calls_own_fixed_line(lang):
    wrong = {
        "te-IN": ("mujhe ajnat nahi andi", "5 जनवरी से", "mujhe ajnat nahi అండి", "They are a student."),
        "hi-IN": ("ते माहीत नाही, विचारावं लागेल.", "అది నాకు తెలియదు అండి", "mujhe ajnat nahi andi"),
        "mr-IN": ("ये नहीं पता, पूछना पड़ेगा।", "అది నాకు తెలియదు అండి", "mujhe ajnat nahi andi"),
        "en-IN": ("mujhe ajnat nahi andi", "ये नहीं पता, पूछना पड़ेगा।", "అది నాకు తెలియదు అండి"),
    }.get(lang, ("mujhe ajnat nahi andi", "5 जनवरी से", "అది నాకు తెలియదు అండి"))
    for bad in wrong:
        c = pg(lang, dict(available="yes", asked_us_something=True, our_answer=bad, our_answer_in_english="Will have to ask", english="Yes. When?"))
        say = hear(c, "Yes. When?")
        assert bad.lower() not in say.text.lower() and LINES[lang]["dont_know"] in say.text, (lang, bad, say.text)


def test_everyday_english_names_and_numbers_are_not_blocked():
    c = pg("te-IN", dict(available="yes", asked_us_something=True, our_answer="5 January నుండి, price ₹7,500 deposit", our_answer_in_english="From 5 January", english="Yes. When?"))
    assert right_language("Deposit ₹5,000 అండి.", "te-IN")
    assert right_language("Price ₹7,500 అండి.", "te-IN")
    assert right_language("Rahul కోసం, 5 January నుండి.", "te-IN")
    assert right_language("Rahul", "te-IN", {"rahul"})
    assert right_language("5000", "te-IN")
    assert right_language("Deposit is ₹5,000 for Rahul.", "en-IN")
    assert not right_language("mujhe ajnat nahi andi", "te-IN")
    assert not right_language("mujhe ajnat nahi andi", "en-IN")
    assert c.may_say("5 January నుండి.", "te-IN") and c.may_say("Deposit కోసం అండి.", "te-IN")


# ---- pre-call language check across all 11 languages ----

def test_marathi_in_hindi_and_hindi_in_marathi_and_assamese_in_bengali_are_caught():
    for marathi in (
        "Admission fee किती आहे, joining ची one-time fee?",
        "Yearly tuition fee किती आहे?",
        "Yearly books आणि uniform चे किती पैसे लागतील?",
        "Parking आहे का?",
        "Warranty किती?",
        "Delivery मिळेल?",
        "Food पाहिजे",
        "ठीक आहे.",
    ):
        assert not right_language(marathi, "hi-IN"), marathi
        assert right_language(marathi, "mr-IN"), marathi
    for hindi in ("Parking है?", "Delivery मिलेगा?", "Food चाहिए", "साल की ट्यूशन फ़ीस कितनी है?"):
        assert not right_language(hindi, "mr-IN"), hindi
        assert right_language(hindi, "hi-IN"), hindi
    assert not right_language("ভাড়া কত ৰ?", "bn-IN")
    assert right_language("Admission fee কত?", "bn-IN")
    assert right_language("Kukatpally से स्कूल बस का साल का कितना है?", "hi-IN", {"Kukatpally"})
    assert right_language("Blue Door AC Repair से delivery मिलेगी?", "hi-IN", {"Blue", "Door", "AC", "Repair"})
    for lang in LANGUAGES:
        assert not right_language("", lang)
        if lang != "en-IN":
            assert not right_language("What is the admission fee?", lang)
            other = "te-IN" if lang != "te-IN" else "ta-IN"
            sample = "అడ్మిషన్ ఫీజు ఎంత?" if other == "te-IN" else "கட்டணம் எவ்வளவு?"
            assert not right_language(sample, lang), (lang, sample)


def test_every_fixed_line_and_example_question_in_caller_passes():
    from caller import group, haggle
    from caller.brief import brief_in_language
    from caller.examples import MACHINES, repair
    from caller.inquiry import SCHOOL
    from caller.lines import A_MONTH_AT_MOST, CAN_YOU, CHARGE_PER, COME_AND_SEE, HOW_MUCH, IS_IT_ALL, IS_IT_WITH, SOMEONE, WITH_ALL
    from caller.tongues import WHEN

    def walk(obj, lang=None):
        if isinstance(obj, str):
            yield lang, obj
        elif isinstance(obj, (list, tuple)):
            for x in obj:
                yield from walk(x, lang)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                yield from walk(v, k if k in LANGUAGES else lang)

    for table in (LINES, CAN_YOU, HOW_MUCH, CHARGE_PER, SOMEONE, A_MONTH_AT_MOST, IS_IT_ALL, IS_IT_WITH, WITH_ALL, COME_AND_SEE, WHEN, group.MANY, group.EACH, group.HOW_MANY, group.ALL):
        for lang, text in walk(table):
            if lang and text.strip():
                plain = re.sub(r"\{\w+\}", "", text).strip()
                if plain:
                    assert right_language(plain, lang, phrase=True), (lang, text)
    for _, usual, extra in haggle.TRADES:
        for thing in (*usual, *([extra] if extra else [])):
            for lang, text in thing.say.items():
                assert right_language(text, lang, phrase=True), (lang, text)
    for ex in (PG, AC, *(repair(m) for m in MACHINES)):
        for lang in ("hi-IN", "te-IN", "en-IN"):
            assert brief_in_language(ex.brief, lang), (ex.id, lang)
    school = SCHOOL.brief()
    for lang in ("hi-IN", "te-IN", "en-IN"):
        assert brief_in_language(school, lang), ("school", lang)
    for lang in NEW:
        for kind in ("pg", "ac"):
            assert brief_in_language(in_(kind, lang), lang), (kind, lang)


def test_marathi_in_from_model_is_refused():
    from caller.brief import NeedMore, from_model
    from tests.test_tasks import ASK, CAKE, question
    import copy

    brief, left_out = from_model(copy.deepcopy(CAKE) | dict(questions=[question("What is the fee?", hi="Admission fee किती आहे?")]), ASK)
    assert not brief.questions and "language" in left_out[0]["why"]
    brief, _ = from_model(copy.deepcopy(CAKE) | dict(area_in=dict(hi="माधापूर मध्ये", te="మాధాపూర్", en="Madhapur")), ASK)
    assert brief.area_in["hi-IN"] == "Madhapur"
    with pytest.raises(NeedMore):
        from_model(copy.deepcopy(CAKE) | dict(want_in=dict(hi="केक आणि डिलिव्हरी", te="చాక్లెట్ కేక్", en="a chocolate cake")), ASK)


def test_pre_call_check_retries_once_and_falls_back_safely():
    from caller.brief import brief_in_language
    from caller.inquiry import SCHOOL

    good_school = SCHOOL.brief()
    bad_questions = list(good_school.questions)
    bad_questions[0] = replace(bad_questions[0], ask=bad_questions[0].ask | {"hi-IN": "Admission fee किती आहे, joining ची one-time fee?"})
    bad_questions[2] = replace(bad_questions[2], ask=bad_questions[2].ask | {"hi-IN": "Yearly books आणि uniform चे किती पैसे लागतील?"})
    bad_brief = replace(good_school, questions=bad_questions)
    assert not brief_in_language(bad_brief, "hi-IN")

    class RetryModel:
        def __init__(self, reply, fail=False):
            self.reply, self.fail, self.calls, self.asked = reply, fail, 0, []

        async def chat(self, messages, schema=None, **_):
            self.calls += 1
            self.asked.append(sorted((schema or {}).get("properties", {})))
            if self.fail:
                raise RuntimeError("offline")
            return self.reply

    # Retry succeeds with good Hindi: only the 2 bad questions are asked, untouched ones stay the same
    fixed_reply = json.dumps(dict(question_1="एडमिशन फ़ीस कितनी है, जो जॉइन करते वक़्त एक बार देनी होती है?", question_3="किताबें और यूनिफ़ॉर्म साल में कितने के आते हैं?"), ensure_ascii=False)
    m = RetryModel(fixed_reply)
    fixed = asyncio.run(in_language(m, bad_brief, "hi-IN"))
    assert m.calls == 1 and m.asked == [["question_1", "question_3"]]
    assert fixed.questions[0].ask["hi-IN"] == "एडमिशन फ़ीस कितनी है, जो जॉइन करते वक़्त एक बार देनी होती है?"
    assert fixed.questions[1].ask["hi-IN"] == good_school.questions[1].ask["hi-IN"]

    # Retry answers in Marathi again, gives nothing, gives English, or errors: safe English fallback, never Marathi, never dropped
    for reply, fail in (
        (json.dumps(dict(question_1="Admission fee किती आहे?", question_3="Books आणि uniform किती?"), ensure_ascii=False), False),
        (json.dumps(dict(question_1="", question_3="")), False),
        ("", False),
        (json.dumps(dict(question_1="What is the admission fee?", question_3="How much are books and uniform?")), False),
        ("", True),
    ):
        m = RetryModel(reply, fail=fail)
        safe = asyncio.run(in_language(m, bad_brief, "hi-IN"))
        assert m.calls == 1 and len(safe.questions) == len(bad_brief.questions)
        assert safe.questions[0].ask["hi-IN"] == bad_brief.questions[0].ask["en-IN"]
        assert safe.questions[2].ask["hi-IN"] == bad_brief.questions[2].ask["en-IN"]
        assert safe.questions[3].ask["hi-IN"] == good_school.questions[3].ask["hi-IN"]

    # Wrong want, area, first_ask also retry once and fall back safely
    bad_pg = replace(BRIEFS["pg"], want_in=BRIEFS["pg"].want_in | {"hi-IN": "PG room आणि food"}, area_in=BRIEFS["pg"].area_in | {"hi-IN": "अमीरपेट मध्ये"}, first_ask=BRIEFS["pg"].first_ask | {"hi-IN": "बेड खाली आहे का?"})
    m = RetryModel(json.dumps(dict(want="PG room आणि food", area="अमीरपेट मध्ये", first_question="बेड आहे का?"), ensure_ascii=False))
    safe_pg = asyncio.run(in_language(m, bad_pg, "hi-IN"))
    assert m.calls == 1
    assert safe_pg.want_in["hi-IN"] == BRIEFS["pg"].want_in["en-IN"]
    assert safe_pg.area_in["hi-IN"] == BRIEFS["pg"].area
    assert "hi-IN" not in safe_pg.first_ask


def test_good_brief_makes_zero_model_calls_before_a_call():
    from caller.inquiry import SCHOOL

    class NeverCalled:
        async def chat(self, *a, **k):
            raise AssertionError("model should not be called when the brief is already in the right language")

    for brief in (SCHOOL.brief(), BRIEFS["pg"], BRIEFS["ac"]):
        for lang in ("hi-IN", "te-IN", "en-IN"):
            assert asyncio.run(in_language(NeverCalled(), brief, lang)) is brief
    for lang in NEW:
        b = in_("pg", lang)
        assert asyncio.run(in_language(NeverCalled(), b, lang)) is b


def test_hunt_checks_and_fixes_wrong_language_before_starting_calls(tmp_path, monkeypatch):
    from caller import hunt as hunts
    from caller.inquiry import SCHOOL

    monkeypatch.setattr(hunts, "RUNS", tmp_path)
    good = SCHOOL.brief()
    bad_qs = list(good.questions)
    bad_qs[0] = replace(bad_qs[0], ask=bad_qs[0].ask | {"hi-IN": "Admission fee किती आहे, joining ची one-time fee?"})
    bad_brief = replace(good, questions=bad_qs)

    class Model(Fake):
        spent = 0.0

        def __init__(self):
            super().__init__()
            self.fix_calls = 0

        async def chat(self, messages, schema=None, **_):
            if schema and "question_1" in schema.get("properties", {}):
                self.fix_calls += 1
                return json.dumps(dict(question_1="एडमिशन फ़ीस कितनी है, एक बार वाली?"), ensure_ascii=False)
            return await super().chat(messages, schema=schema)

    class OneTurnLine:
        kind, knows_ai, timing = "practice", True, []

        def __init__(self, place):
            self.place, self.said = place, []

        async def connect(self): pass
        async def close(self): pass

        async def say(self, text):
            self.said.append(text)
            return None

        async def hear(self):
            raise ConnectionError("done")

    client = Model()
    h = hunts.Hunt(client, bad_brief)
    p1, p2 = Place("s1", "School 1", "hi-IN"), Place("s2", "School 2", "hi-IN")
    h.lines["s1"], h.lines["s2"] = (p1, OneTurnLine(p1)), (p2, OneTurnLine(p2))
    asyncio.run(h.run())
    assert client.fix_calls == 1
    assert h.calls["s1"].brief.questions[0].ask["hi-IN"] == "एडमिशन फ़ीस कितनी है, एक बार वाली?"
    assert h.calls["s2"].brief.questions[0].ask["hi-IN"] == "एडमिशन फ़ीस कितनी है, एक बार वाली?"


def test_new_language_translation_rejects_hindi_for_marathi():
    own = SAVED["ac:mr-IN"]

    class Model:
        def __init__(self): self.calls = 0

        async def chat(self, *a, **k):
            self.calls += 1
            q1 = "आज कितने बजे तक आ जाओगे?" if self.calls == 1 else own["ask"][0]
            return json.dumps(dict(want=own["want"], area=own["area"], thing_1=own["must"][0], thing_2=own["must"][1], question_1=q1, question_2=own["ask"][1]), ensure_ascii=False)

    m = Model()
    got = asyncio.run(in_language(m, BRIEFS["ac"], "mr-IN"))
    assert m.calls == 2 and got.questions[0].ask["mr-IN"] == own["ask"][0]


def test_nudge_rejects_marathi_in_hindi_and_retries():
    from caller.nudge import understood

    class Model:
        def __init__(self): self.calls = 0

        async def chat(self, *a, **k):
            self.calls += 1
            hi = "Parking आहे का?" if self.calls == 1 else "Parking है क्या?"
            return json.dumps(dict(kind="ask", english="Is there parking?", label="Parking", answer="yes_no", hi=hi), ensure_ascii=False)

        async def decide(self, state, questions):
            return {k: {"probabilities": {"same": 0.9, "nothing": 0.9}} for k in questions}

    m = Model()
    got = asyncio.run(understood(m, BRIEFS["pg"], "ask about parking", ["hi-IN"], None))
    assert m.calls == 2 and got["say"]["hi-IN"] == "Parking है क्या?"


@pytest.mark.parametrize("now, words, to", [
    ("en-IN", "No, I don't know Tamil, speak English", None), ("en-IN", "No English, speak Tamil", "ta-IN"), ("en-IN", "I speak Hindi not English", "hi-IN"),
    ("hi-IN", "Hindi nahi, Telugu mein boliye", "te-IN"), ("hi-IN", "Telugu nahi aati, Hindi mein boliye", None), ("hi-IN", "हिंदी नहीं आती, मराठी बोला", "mr-IN")])
def test_the_no_belongs_to_the_nearest_language(now, words, to):
    assert Switch(now).hear(words) == to


def test_a_hindi_reply_does_not_turn_the_call_marathi():
    """Real replies, 27 Dec. "ते" and "हे" were found inside "नमस्ते" and "चाहेंगे", so she went on in Marathi."""
    for words in ("नमस्ते, हाँ हो जाएगा। आप कब आना चाहेंगे?", "नमस्ते! हाँ, बिल्कुल हो जाएगा। आप कब आना चाहेंगे?"):
        for hint in ((), ("hi-IN", 0.95)):
            assert Switch("hi-IN").hear(words, *hint) is None
    assert Switch("hi-IN").hear("नमस्कार, हो मिळेल. तुम्ही कधी येणार आहात?") == "mr-IN"
    assert Switch("mr-IN").hear("नमस्ते, हाँ हो जाएगा। आप कब आना चाहेंगे?") == "hi-IN"


def test_indian_vowel_signs_stay_part_of_the_word_across_patterns():
    from caller import agent, brief, haggle, money, switch
    from caller.examples import PG, repair
    # 1. SAYS_YES: "जी" inside "बिजी" must not mark utilities included; real "जी" and "अच्छा" still work
    c = Call(Fake(dict(available="yes", price=7500), dict(available="yes", price=7500)),
             PG.brief, Place("p1", "Test PG", "hi-IN"), Board(), practice=True)
    c.start()
    assert hear(c, "हाँ, 7500 रुपये महीना है।").move == "covers"
    hear(c, "मैं अभी बिजी हूँ।")
    assert c.facts.usual == {"Water": None, "Cleaning": None}
    assert agent.SAYS_YES.search("हाँ जी।") and agent.STARTS.match("अच्छा, 7500 है।")
    assert not agent.SAYS_YES.search("मर्जी नहीं है") and not agent.SAYS_YES.search("ఆంధ్ర బ్యాంక్ పక్కన")
    # 2. AFTER_LOOKING: Telugu "చూసి " matches so an inspection estimate is dropped
    gy = repair("geyser").brief
    c2 = Call(Fake(dict(available="yes", price=1300, item_1="included", item_2="included", other_charges="none")),
              gy, Place("p2", "Test Repair", "te-IN"), Board(), practice=True)
    c2.start()
    hear(c2, "అవును, గీజర్ చూసి చెప్తాను, 1300 అవుతుంది.")
    assert c2.facts.price is None and any("after a look" in d for d in c2.dropped)
    # 7. OTHER_DAY: "लोकल" does not clear today-availability
    c3 = Call(Fake(dict(available="yes", price=1100, item_1="included", item_2="included", other_charges="none")),
              gy, Place("p3", "Local Repair", "hi-IN"), Board(), practice=True)
    c3.start()
    hear(c3, "हाँ जी, लोकल से ही हैं, 1100 रुपये लगेंगे।")
    assert c3.facts.available is True
    # 12 & 17. haggle, agent, brief, money patterns respect Indian vowel signs and keep real matches
    assert not haggle.part_of(haggle.FOOD, "ఎలక్ట్రిసిటీ బిల్ వేరే") and not haggle.part_of(haggle.FOOD, "సెక్యూరిటీ డిపాజిట్ వేరే")
    assert haggle.part_of(haggle.FOOD, "టీ ఇస్తాము")
    assert not agent.CLEAR_NO.search("कीमत 8000 है") and not agent.CLEAR_NO.search("बसों की सुविधा है") and agent.CLEAR_NO.search("मत करो")
    assert not agent.SELF.search("हमेशा चालू रहता है") and agent.SELF.search("हम कर देंगे")
    assert not brief.FROM.search("पैसे 8000 लगेंगे") and brief.FROM.search("5 तारीख से")
    assert not brief.UNTIL.search("इस हफ्ते की शामें") and not brief.UNTIL.search("హైదరాబాద్‌లో") and brief.UNTIL.search("శుక్రవారం లోపు")
    assert not money.tells_money("पैसे के बारे में विचार करेंगे") and 30 not in money.said("అరే") and 30 in money.said("అర గంట")
    assert not switch.ONLY_MARATHI.search("रूमचा")


def test_two_language_switch_and_bengali_polite_request():
    assert Switch("en-IN").hear("No English, speak Tamil") == "ta-IN"
    assert Switch("hi-IN").hear("Hindi nahi, Telugu mein boliye") == "te-IN"
    assert Switch("hi-IN").hear("हिंदी नहीं आती, मराठी बोला") == "mr-IN"
    assert Switch("hi-IN").hear("বাংলায় বলুন না") == "bn-IN"
    # "I don't speak Hindi" (without naming another language) and bare "no" must not switch
    assert Switch("en-IN").hear("I don't speak Hindi") is None
    assert Switch("hi-IN").hear("Hindi nahi aati") is None
    assert Switch("hi-IN").hear("বাংলা জানি না") is None
    assert Switch("hi-IN").hear("no") is None and Switch("hi-IN").hear("না") is None


def test_geyser_coming_today_read_back_uses_everyday_hindi_and_telugu():
    from caller.lines import detail_text
    assert detail_text("hi-IN", "Coming today", "by 6 pm") == "आज 6 pm"
    assert detail_text("te-IN", "Coming today", "by 5:30 pm") == "ఈరోజు 5:30 pm"
    assert detail_text("en-IN", "Coming today", "by 7 pm") == "coming today 7 pm"
