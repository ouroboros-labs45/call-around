import asyncio
import json
import re

import pytest

from dataclasses import replace

from caller.agent import Call, Place, heard_schema
from caller.board import Board, Quote
from caller.examples import PG
from caller.hunt import PersonLine, PracticeLine
from caller.lines import LINES
from caller.practice import Reply

PLAIN = replace(PG.brief, reason={}, limit=None, questions=[replace(q, less={}) for q in PG.brief.questions])     # no reason to offer, nothing else to ask for
from caller.money import has_spelled_thousand, is_range, numbers, rupees


def charges(text):
    """"delivery 40; maintenance 300 a month" as the notes would have it. Without a unit it is for the same thing as the price."""
    if not isinstance(text, str):
        return text
    out = []
    for part in text.split(";") if text != "none" else ():
        amount, per = re.search(r"\d+", part), re.search(r"\b(month|day|visit|piece|once)\b", part)
        out.append(dict(name=re.split(r"\s\d", part.strip())[0], amount=int(amount[0]) if amount else None, per=per[1] if per else "?" if amount else "unclear"))
    return out


class Fake:
    """Stands in for Sarvam: returns prepared notes and prepared firmness."""

    def __init__(self, *notes, firm=0.95):
        self.notes, self.firm, self.mood = list(notes), firm, None
        self.told = self.all_in = self.fits = self.asks = 1.0

    async def chat(self, messages, schema, **_):
        if schema["required"] == ["english"]:           # only the caption, asked for when the notes have none
            return json.dumps(dict(english=getattr(self, "caption", "")))
        note = dict.fromkeys(schema["required"])
        note.update(self.notes.pop(0) if self.notes else {})
        if "other_charges" in note:
            monthly = " per month" in str(messages)
            note["other_charges"] = charges(note["other_charges"])
            for x in note["other_charges"] or ():
                x["per"] = x["per"].replace("?", "month" if monthly else "once")
        assert note.keys() == set(schema["required"]), "a test note with a field the form does not have"
        return json.dumps(note)

    async def decide(self, state, questions):
        if "said" in questions:       # the last check on an agreed price
            return {"said": {"probabilities": {"yes": self.firm, "no": 0, "hedged": 1 - self.firm}}}
        if "answer" in questions:     # is our answer in the facts?
            return {k: {"probabilities": {"stated": self.told, "all_in": self.all_in, "gives_it": self.fits}} for k in questions}
        if "who" in questions:        # did they really ask who is calling?
            return {"who": {"probabilities": {"asks": self.asks}}}
        if self.mood:
            return {"price": {"probabilities": {self.mood: 1.0}}}
        return {"price": {"probabilities": {"firm": self.firm, "vague": 1 - self.firm, "refused": 0}}}


def call(*notes, board=None, firm=0.95, lang="en-IN", **brief):
    c = Call(Fake(*notes, firm=firm), replace(PLAIN, **brief), Place("a", "A PG", lang), board or Board())
    c.start()
    return settled(c)


def settled(c):
    """What the price usually covers is known already, the other numbers were read back, and the questions before the bargaining are over.
    They have their own tests, in test_bargaining.py, test_languages.py and test_asked_back.py."""
    c.asked["details"] = 1
    c.asked["everyday"] = 2
    c.facts.usual = dict.fromkeys(c.facts.usual, "included")
    return c


def hear(c, words):
    return asyncio.run(c.hear(words))


def rival(monthly=7000, firm=True, food=True, owner="b"):
    return Quote(owner, "B PG", monthly, ("food",) if food else (), firm, "...", 1)


ALL = dict(answer_1="5000", other_charges="none", answer_2="included", answer_3="10 pm")
KNOWN = "Yes. 9000 with food, deposit 5000, electricity included, back by 10 pm, nothing else"


def test_numbers_in_every_script():
    for text in ("7,500", "७५०० रुपये", "7.5 हज़ार", "साढ़े 7 हज़ार", "7.5k", "రూ. ౭౫౦౦"):
        assert numbers(text) == {7500}, text
    assert numbers("6500 और खाना 2000") == {6500, 2000}
    assert numbers("nine thousand five hundred a month") == {9500}
    assert numbers("Seven thousand, food two thousand") == {7000, 2000}
    assert numbers("seventy-five hundred") == {7500}
    assert not has_spelled_thousand("nine thousand")
    assert has_spelled_thousand("सात हज़ार") and not has_spelled_thousand("7 हज़ार")
    assert (rupees(7500), rupees(125000), rupees(900)) == ("7,500", "1,25,000", "900")


def test_the_ways_people_say_amounts():
    for text, want in {
        "Rs.7000": {7000}, "₹7500/-": {7500}, "7,500.": {7500}, "7300-కి ఇస్తాను": {7300}, "15 hundred": {1500},
        "डेढ़ हज़ार": {1500}, "ढाई हज़ार": {2500}, "सवा 7 हज़ार": {7250}, "पौने 8 हज़ार": {7750},
        "7 వేల 500": {7500}, "8 thousand 500": {8500}, "7 से 8 हज़ार": {7000, 8000}, "7-8 हज़ार": {7000, 8000},
        "6 हज़ार, खाना 2 हज़ार": {6000, 2000}, "7.5": set(), "9:30 बजे": {9, 30}, "8500 रुपये, 2 महीने": {8500, 2},
    }.items():
        assert numbers(text) == want, text


def test_every_language_has_every_line():
    assert all(lines.keys() | {"why_not", "own_quote", "own_why_not", "own_price", "own_old", "group", "for_one", "changed", "meter"} == LINES["en-IN"].keys() for lines in LINES.values())       # the caller goes without those where they are missing


def test_says_it_is_an_ai_and_recorded_first():
    for lang in ("hi-IN", "te-IN", "en-IN"):
        lines = LINES[lang]
        assert "AI" in lines["open"]
        assert any(w in lines["open"] for w in ("recorded", "record हो रही", "record అవుతోంది"))


def test_uses_a_real_firm_rival_price():
    c = call(dict(price=9000, item_1="included", **ALL), board=Board([rival(7000)]))
    assert hear(c, KNOWN).move == "counter"
    say = hear(c, "No, 9000")
    assert say.move == "rival" and "7,000" in say.text and say.rival.place_id == "b"


def test_never_uses_a_vague_rival_or_one_without_food_or_its_own():
    for bad in (rival(firm=False), rival(food=False), rival(owner="a"), rival(9500)):
        c = call(dict(price=9000, item_1="included", **ALL), board=Board([bad]))
        hear(c, KNOWN)
        assert hear(c, "No, 9000").move == "push"


def test_rival_who_took_the_price_back_is_not_used():
    c = call(dict(price=9000, item_1="included", **ALL), board=Board([rival(7000), rival(7000, firm=False)]))
    hear(c, KNOWN)
    assert hear(c, "No, 9000").move == "push"


def test_price_the_owner_never_said_is_dropped():
    c = call(dict(available="yes", price=6000))
    hear(c, "Yes, come and see")
    assert c.facts.price is None and c.dropped == ["price=6000"]


def test_a_cut_is_worked_out_from_the_known_price():
    c = call(dict(price=9000, item_1="included", **ALL), dict(price=8500))
    hear(c, KNOWN)
    hear(c, "I can reduce 500")
    assert c.amount == 8500


def test_extra_food_counts_in_the_monthly_price():
    c = call(dict(price=6500, item_1="extra"), dict(item_1_cost=2000))
    assert hear(c, "6500, food is extra").move == "cost:food"
    assert not c.board.quotes, "no quote until we know what the price covers"
    hear(c, "2000")
    assert c.amount == 8500 and c.board.latest("a").amount == 8500


def test_agreeing_to_our_offer_sets_the_price():
    c = call(dict(price=9000, item_1="included", **ALL), dict(agreed_to_our_amount=True))
    assert hear(c, KNOWN).move == "counter" and c.offer == 5500
    hear(c, "Okay fine")
    assert c.amount == 5500 and c.board.latest("a").firm


def test_vague_owner_ends_not_fixed():
    c = call(dict(price=7000, item_1="included", **ALL), firm=0.2)
    assert hear(c, KNOWN.replace("9000", "around 7000")).move == "counter"
    assert hear(c, "Come and see").move == "include"
    assert hear(c, "Come and see").move == "confirm"
    assert hear(c, "We will see").move == "confirm"
    assert hear(c, "We will see").done
    assert c.outcome == "price not fixed" and not c.summary()["firm"]


def test_stops_when_asked():
    c = call(dict(wants_no_calls=True))
    say = hear(c, "Don't call me")
    assert say.done and say.move == "bye_stop"


def test_full_pg_ends_politely():
    c = call(dict(available="no"))
    assert hear(c, "No, full").done and c.outcome == "not available"


def test_free_written_answers_are_checked():
    c = call(about="A student moving in on 5 January.")
    assert c.may_say("They are a student, moving in on 5 January.")
    for bad in ("Another PG gave us 5000.", "They can pay 8000.", "I will book it now.", "सात हज़ार देंगे", "x" * 201):
        assert not c.may_say(bad), bad


def test_unchecked_answer_is_replaced():
    c = call(dict(available="yes", asked_us_something=True, our_answer="They will pay 9999"))
    assert hear(c, "Yes. When will they come?").text.startswith(LINES["en-IN"]["dont_know"])


def test_admits_being_an_ai_and_will_not_book():
    c = call(dict(available="yes", asks_who_is_calling=True), dict(price=7000, wants_booking_or_advance=True))
    assert hear(c, "Are you a robot?").text.startswith("I'm an AI")
    assert hear(c, "7000. Pay advance now").text.startswith("I can't do the booking")


def test_silence_does_not_loop_forever():
    c = call()
    assert [hear(c, "").move for _ in range(3)] == ["again", "again", "bye_none"]


def test_owner_who_answers_nothing_still_ends():
    c, n = call(), 0
    while not hear(c, "hmm").done:
        n += 1
        assert n < 25


EXTRA = dict(price=7000, item_1="extra", item_1_cost=2500, **ALL)


def test_one_number_against_an_all_in_price_is_all_in():
    c = call(EXTRA, dict(price=8200))
    assert hear(c, "7000, food extra 2500, deposit 5000, back by 10 pm, nothing else").move == "counter"
    hear(c, "Not that low. Give 8200.")
    assert c.amount == 8200 and c.facts.covers["food"].state == "included"


OVER = "7000, food extra 2500, deposit 5000, back by 10 pm, nothing else"


def test_a_number_in_answer_to_our_all_in_offer_is_all_in_too():
    """We said "5,600 with food". "6500" is then with food, and the read-back says so."""
    c = call(EXTRA, dict(price=6500), {}, {})
    assert "including food" in hear(c, OVER).text
    hear(c, "I can do 6500")
    assert c.amount == 6500 and c.covers == ("food",) and c.board.rival_below("z", 9999, ("food",)) is None, "others hear it only after the read-back"
    while c._open_line()["move"] != "confirm":
        say = hear(c, "No")
    assert "6,500" in say.text and "including food" in say.text


@pytest.mark.parametrize("words, note", [("6500, food is separate", dict(price=6500, item_1="extra")), ("6500, food separate", dict(price=6500)), ("6500 for the room", dict(price=6500)), ("6500, so 9000 with food", dict(price=6500, total=9000)),
                                         ("6500, food extra 2500", dict(price=6500, item_1="extra", item_1_cost=2500))])
def test_unless_they_say_that_something_is_on_top(words, note):
    c = call(EXTRA, note)
    hear(c, OVER)
    hear(c, words)
    assert c.amount == 9000 and c.facts.covers["food"].state == "extra"


def test_a_correction_is_read_back_again():
    c = call(EXTRA, dict(price=6500, item_1="extra"), dict(price=6500, total=6500), bargain=False)
    assert hear(c, OVER).move == "confirm"
    assert "9,000" in hear(c, "No, 6500 for the room and the food separate").text
    assert hear(c, "No, 6500 with everything").done and c.amount == 6500 and c.outcome == "price not fixed", "read back twice at most"


def test_a_late_no_does_not_mean_full():
    c = call(dict(available="yes"), dict(available="no", answer_3="no limit"), dict(available="no"))
    hear(c, "Yes")
    assert not hear(c, "No, no limit").done
    assert hear(c, "Sorry, it is full now").done


def test_an_amount_in_words_is_not_used_against_others_until_confirmed():
    c = call(dict(price=7000, item_1="included", **ALL))
    hear(c, "सात हज़ार, खाना शामिल, 5000 deposit" .replace("5000 deposit", ""))
    assert c.amount == 7000 and not c.board.latest("a").firm


def test_play_button_has_the_line_with_the_price():
    c = call(dict(price=7000, item_1="included", **ALL), dict(), dict())
    asyncio.run(c.hear(KNOWN.replace("9000", "7000"), "price.wav"))
    asyncio.run(c.hear("No less", "no.wav"))
    asyncio.run(c.hear("Yes, fixed", "yes.wav"))
    assert c.board.latest("a").clip == "price.wav" and c.board.latest("a").firm


# ---- found in review, 25 December ----

def priced(*later, **brief):
    c = call(dict(price=7000, item_1="included"), *later, **brief)
    hear(c, "Yes, 7000 with food")
    assert c.board.latest("a").firm
    return c


def test_a_price_taken_back_is_not_quoted_to_others():
    c = priced(dict())
    c.client.mood = "vague"
    hear(c, "7000 is only an estimate, we will see")
    assert c.board.rival_below("b", 9000, ("food",)) is None


def test_a_room_that_is_now_full_is_not_quoted():
    c = priced(dict(available="no"))
    assert hear(c, "Sorry, it is full now").done
    assert c.board.rival_below("b", 9000, ("food",)) is None


def test_a_price_that_no_longer_covers_food_is_not_quoted():
    c = priced(dict(price=8000, item_1="extra"))
    assert hear(c, "8000 without food, food is extra").move == "changed:item:food"
    assert hear(c, "It is extra").move == "cost:food"
    assert c.board.rival_below("b", 9000, ("food",)) is None


def test_other_talk_does_not_undo_a_price():
    c = priced(dict(answer_1="5000"))
    c.client.mood = "unrelated"
    hear(c, "Deposit is 5000")
    assert c.board.latest("a").firm


def test_room_alone_is_not_read_as_all_in():
    c = call(EXTRA, dict(price=6500, item_1="extra"))
    hear(c, "7000, food extra 2500, deposit 5000, back by 10 pm, nothing else")
    hear(c, "6500 for the room, food is extra")
    assert c.amount == 9000


def test_never_claims_to_be_a_person_or_names_a_price_freely():
    c = call(dict(available="yes", asked_us_something=True, our_answer="I am a real person"))
    assert hear(c, "Yes. Who is this?").text.startswith("I'm an AI")
    c.heard_numbers.add(7000)
    assert not c.may_say("They can pay 7000") and not c.may_say("I am a human")


def test_silence_at_the_confirm_step_is_not_a_yes():
    c = call(dict(price=7000, item_1="included", **ALL), dict())
    c.bargained, c.stopped_haggling = ["counter"], True
    assert hear(c, KNOWN.replace("9000", "7000")).move == "confirm"
    assert [hear(c, "").done for _ in range(3)] == [False, False, True]
    assert not c.summary()["firm"] and not c.board.latest("a").firm


def test_an_answer_after_could_you_repeat_still_counts():
    c = call(dict(price=9000, item_1="included", **ALL), dict(agreed_to_our_amount=True))
    assert hear(c, KNOWN).move == "counter"
    assert hear(c, "").move == "again"
    hear(c, "Yes okay")
    quote = c.board.latest("a")
    assert quote.amount == 5500 and "5,500" in quote.answering


def test_ranges_phone_numbers_and_plain_words():
    assert is_range("7 से 8 हज़ार") and is_range("7000 to 8000") and not is_range("7000, deposit 8000")
    assert numbers("98765 43210") == set() and numbers("call +91 9876543210") == set()
    assert not has_spelled_thousand("OK, come back")
    assert numbers("7 వేల 5 వందలు") == {7500}
    c = call(dict(price=7000, item_1="included"))
    hear(c, "7 to 8 thousand with food")
    assert not c.board.latest("a").firm


class Ear:
    def __init__(self, *events, error=None):
        self.list, self.error = events, error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def feed(self, pcm):
        pass

    async def events(self):
        for e in self.list:
            yield e
        if self.error:
            raise self.error


class Hunting:
    def __init__(self, ear):
        self.client = type("C", (), {"listen": lambda _, lang, silence_ms=600: ear})()
        self.brief = PG.brief

    def tell(self, *_, **__):
        pass


def test_half_a_sentence_is_not_an_answer():
    from caller.sarvam import LostLine
    half = Ear(dict(event="transcript.final", text="7000"), error=LostLine("gone"))
    line = PracticeLine(Hunting(half), PG.places[0])
    with pytest.raises(LostLine):
        asyncio.run(line._transcribe(half, bytes(6400), PG.places[0].place))


def test_hanging_up_stops_our_line_at_once():
    async def go():
        async def speak(*_):
            for _ in range(5):
                yield bytes(32000)

        class Socket:
            sent = 0

            async def send_text(self, _):
                pass

            async def send_bytes(self, pcm):
                self.sent += 1
                line.gone.set()

        hunt = Hunting(None)
        hunt.client.speak = speak
        line = PersonLine(hunt, Place("you", "Your PG", "en-IN"))
        line.socket = Socket()
        line.here.set()
        with pytest.raises(ConnectionError):
            await asyncio.wait_for(line.say("Hello"), 1)
        assert line.socket.sent == 1

    asyncio.run(go())


def test_listening_stops_at_the_spending_limit():
    from caller.sarvam import Listener, OverBudget, Sarvam
    client = Sarvam(key="none", max_rupees=1)
    client.spent = 1
    with pytest.raises(OverBudget):
        asyncio.run(Listener(client, "en-IN").feed(bytes(3200)))


def test_a_firm_counter_offer_is_still_read_back():
    c = call(dict(price=9000, item_1="included", **ALL), dict(price=7800), dict())
    hear(c, KNOWN)
    c.no_more = True
    say = hear(c, "I can do seven thousand eight hundred")
    assert say.move == "confirm" and "7,800" in say.text
    c.client.mood = "vague"
    assert hear(c, "First come and see the room").done
    assert c.outcome == "price not fixed" and not c.board.latest("a").firm


def test_word_times_count_from_the_start_of_the_clip(tmp_path):
    line = PersonLine(Hunting(None), Place("you", "Your PG", "en-IN"))
    line.hunt.folder = tmp_path
    line.fed, line.recording = 32000 * 10, bytearray(32000 * 4)     # the clip is seconds 6 to 10
    line.heard_words = [dict(text="old", start=2, end=2.5), dict(text="7800", start=7, end=7.5)]
    line.finals.put_nowait(("7800", False))
    assert asyncio.run(line.hear()) == ("7800", "you-01-them.wav")
    assert line.timing == [dict(text="7800", start=1, end=1.5)]


def test_a_charge_they_name_stays_out_of_the_price():
    c = call(dict(price=7000, item_1="included", answer_1="5000", answer_2="separate"), dict(price=1000, other_charges="AC 1000 a month"), bargain=False)
    assert hear(c, "7000 with food, deposit 5000, electricity separate by meter").move == "ask:Night timing"
    assert "AC" not in hear(c, "AC is 1000 extra").text.split("extra on top")[0] and c.asked.get("charges") is None
    assert c.amount == 7000 and c.facts.other_charges == "AC ₹1,000 a month"


def test_an_amount_the_owner_did_not_name_is_dropped():
    c = call(dict(available="yes", other_charges="water 300 a month"))
    hear(c, "Yes, there is a room")
    assert c.extra == 0 and "amount unclear" in c.facts.other_charges and c.dropped


def test_we_are_listening_before_they_start_to_speak(tmp_path):
    """The link once took three seconds to open while they were already talking, which left a long silence after it."""
    order = []

    class Slow(Ear):
        async def __aenter__(self):
            await asyncio.sleep(0.3)
            order.append("listening")
            return self

        async def __aexit__(self, *_):
            order.append("closed")

    class Client:
        def listen(self, *_):
            return Slow(dict(event="transcript.final", text="7000"))

        async def speak_all(self, *_):
            return bytes(6400)

    async def go():
        hunt = Hunting(None)
        hunt.client, hunt.folder, hunt.id = Client(), tmp_path, "x"
        hunt.tell = lambda kind, *_, **__: order.append(kind)
        line = PracticeLine(hunt, PG.places[0])
        line._last = "Hello"
        line.mind.reply = lambda _: asyncio.sleep(0, Reply("7000"))
        with pytest.raises(Exception, match="stopped early"):      # this ear answers before the clip is over
            await line.hear()
    asyncio.run(go())
    assert order == ["listening", "sound", "closed"]


def test_last_words_are_not_lost_when_the_first_part_is_written_down_late():
    loud = b"\x00\x40" * 1600

    class Late(Ear):
        async def events(self):
            await asyncio.sleep(1.1)
            yield dict(event="transcript.final", text="8000 only", words=[dict(text="only", start=0, end=0.2)])
            await asyncio.sleep(0.2)
            yield dict(event="transcript.final", text="for students", words=[dict(text="students", start=0.7, end=1.0)])

    line = PracticeLine(Hunting(None), PG.places[0])
    assert asyncio.run(line._transcribe(Late(), loud * 10, PG.places[0].place)) == "8000 only for students"


# ---- the line that says it is an AI, only when asked ----

@pytest.mark.parametrize("words, note", [("No, 5900 is fixed", dict(asks_who_is_calling=True)), ("Nothing else, just the deposit", dict(asks_about_recording=True)),
                                         ("Which company is your AC?", dict(asked_us_something=True, our_answer="I am an AI assistant.", our_answer_in_english="I am an AI assistant."))])
def test_the_ai_line_is_not_said_when_nobody_asked(words, note):
    c = call(dict(available="yes"), note)
    c.client.asks = 0.05
    hear(c, "Yes")
    assert "AI" not in hear(c, words).text


def test_if_that_cannot_be_checked_it_says_what_it_is():
    c = call(dict(available="yes", asks_who_is_calling=True))
    real = c.client.decide

    async def decide(state, questions):
        if "who" in questions:
            raise RuntimeError("no answer")
        return await real(state, questions)
    c.client.decide = decide
    assert "AI" in hear(c, "And you would be?").text


def test_an_answer_with_an_extra_promise_is_not_said():
    note = dict(available="yes", asked_us_something=True, our_answer="They will bring it today.", our_answer_in_english="They will bring it today.")
    c = call(note)
    c.client.all_in = 0.1
    assert "bring" not in hear(c, "When should we come?").text
    c = call(note, dict(our_answer="Today.", our_answer_in_english="Today."))
    holds = iter((0.1, 1.0))
    real = c.client.decide

    async def decide(state, questions):
        if "answer" in questions:
            c.client.all_in = next(holds)
        return await real(state, questions)
    c.client.decide = decide
    assert hear(c, "When should we come?").text.startswith("Today."), "a second look at only the facts finds it"


def test_a_question_in_place_of_a_yes_gets_an_answer_and_the_price_is_asked_once_more():
    c = call(dict(available="yes", price=7000, item_1="included", other_charges="none"), dict(asks_who_is_calling=True), bargain=False, questions=[])
    assert "7,000" in hear(c, "Yes, 7000 with food, nothing else").text
    c.client.firm = 0.1
    say = hear(c, "Where are you calling from, a robot?")
    assert "AI" in say.text and "7,000" in say.text and not say.done
    c.client.firm = 0.95
    assert hear(c, "Yes, 7000 is fixed").done and c.outcome == "price agreed"


def test_the_price_is_not_read_back_for_ever():
    c = call(dict(available="yes", price=7000, item_1="included", other_charges="none"), bargain=False, questions=[], firm=0.1)
    hear(c, "Yes, 7000 with food, nothing else")
    assert not hear(c, "Who is this?").done
    assert hear(c, "Who is this?").done and c.outcome == "price not fixed"


@pytest.mark.parametrize("words, note", [("Nothing else, just a 4500 security deposit", dict(other_charges="security deposit 4500", answer_1="4500")), ("Nothing else, deposit 4500", dict(answer_1="4500"))])
def test_a_deposit_that_is_its_own_question_is_not_a_charge(words, note):
    c = call(dict(available="yes", price=7000, item_1="included"), note, bargain=False, questions=PLAIN.questions[:1])
    hear(c, "Yes, 7000 with food")
    assert c._open_line()["move"] == "ask:Deposit"
    say = hear(c, words)
    assert c.facts.charges == [] and c.facts.answers == {"Deposit": "4500"} and "extra" not in say.text


def test_nobody_is_asked_to_drop_a_deposit():
    c = call(dict(available="yes", price=7000, item_1="included", other_charges="security deposit 4500"), {}, {}, {}, questions=[])
    said = [hear(c, w).move for w in ("7000 with food, and a 4500 security deposit", "No, fixed", "No, fixed")]
    assert "waive" not in said and c.facts.charges


def test_a_fee_for_handling_the_deposit_stays_a_charge():
    c = call(dict(available="yes", price=7000, item_1="included"), dict(other_charges="deposit 4500; deposit processing fee 300 once", answer_1="4500"), bargain=False, questions=PLAIN.questions[:1])
    hear(c, "Yes, 7000 with food")
    say = hear(c, "4500 deposit plus 300 deposit processing fee, one time")
    assert [(x.name, x.amount) for x in c.facts.charges] == [("deposit processing fee", 300)] and "300" in say.text and "4,500" not in say.text


def test_an_advance_that_is_not_the_deposit_we_asked_about_stays():
    c = call(dict(available="yes", price=7000, item_1="included"), dict(other_charges="deposit 4500; advance 2000", answer_1="4500"), bargain=False, questions=PLAIN.questions[:1])
    hear(c, "Yes, 7000 with food")
    hear(c, "deposit 4500 and advance 2000")
    assert [x.amount for x in c.facts.charges] == [2000]


def test_each_sentence_of_an_answer_is_checked():
    note = dict(our_answer="On 5 January. They will bring cash.", our_answer_in_english="On 5 January. They will bring cash.")
    c = call(dict(available="yes", asked_us_something=True) | note, note)
    real, seen = c.client.decide, []

    async def decide(state, questions):
        if "answer" in questions:
            seen.append(state["answer"])
            good = "cash" not in state["answer"]
            return {k: {"probabilities": dict.fromkeys(("stated", "all_in", "gives_it"), 0.9 if good else 0.1)} for k in questions}
        return await real(state, questions)
    c.client.decide = decide
    assert "cash" not in hear(c, "When do they need it?").text and any("cash" in x for x in seen) and "On 5 January." in seen


def test_a_statement_about_us_does_not_get_the_price_read_back_again():
    c = call(dict(available="yes", price=7000, item_1="included", other_charges="none"), {}, bargain=False, questions=[], firm=0.1)
    hear(c, "Yes, 7000 with food, nothing else")
    assert "7,000" not in hear(c, "You are an AI.").text


def test_the_ai_line_is_not_repeated_on_a_doubt():
    c = call(dict(available="yes"), dict(asks_who_is_calling=True))
    c.client.asks = 0.5
    assert "AI" in hear(c, "Who is this?").text and "AI" not in hear(c, "Yes, 5900 is final").text
    assert "AI" in hear(c, "Who is this?").text, "asked in plain words it is always said"


@pytest.mark.parametrize("answered, missing", [(1, 2), (2, 1)])
def test_of_two_questions_at_once_the_one_not_answered_is_asked_again(answered, missing):
    qs = [PLAIN.questions[0], PLAIN.questions[2]]
    c = call(dict(available="yes", price=7000, item_1="included", other_charges="none"), {f"answer_{answered}": ("5000", "10 pm")[answered - 1]}, bargain=False, questions=qs)
    hear(c, "Yes, 7000 with food, nothing else")
    assert c._open_line()["moves"] == [f"ask:{q.label}" for q in qs]
    hear(c, ("The deposit is 5000", "The gate closes at 10 pm")[answered - 1])
    assert c._open_line()["moves"] == [f"ask:{qs[missing - 1].label}"]
    c.client.notes = [{}]
    say = hear(c, "Hmm, the room is big")
    assert say.move == ("ask:Deposit" if missing == 1 else "confirm"), "asked twice, then we go on. The deposit gets a third try"


def test_two_questions_nobody_answers_are_not_asked_for_ever():
    c = call(dict(available="yes", price=7000, item_1="included", other_charges="none"), {}, {}, {}, bargain=False, questions=[PLAIN.questions[0], PLAIN.questions[2]])
    hear(c, "Yes, 7000 with food, nothing else")
    hear(c, "The room is big")
    assert hear(c, "It has a window").move == "ask:Deposit", "the deposit is asked once more by itself"
    assert hear(c, "It has a door").move == "confirm"


def test_the_deposit_in_place_of_a_yes_is_noted_and_the_price_is_read_back_once_more():
    c = call(dict(available="yes", price=8500, item_1="included", other_charges="none"), {}, {}, dict(answer_1="8500"), dict(agreed_to_our_amount=True), bargain=False, questions=PLAIN.questions[:1])
    hear(c, "Yes, 8500 with food, nothing else")
    hear(c, "Big room")
    while c._open_line()["move"] != "confirm":
        hear(c, "Big room")
    c.client.notes, c.client.mood = [dict(answer_1="8500")], "unrelated"
    say = hear(c, "The deposit will be 8500")
    assert say.move == "confirm" and c.facts.answers["Deposit"] == "8500" and c.amount == 8500 and c.outcome == "in progress"
    c.client.notes, c.client.mood = [dict(agreed_to_our_amount=True)], None
    assert hear(c, "Yes, 8500 is final").done and c.outcome == "price agreed"
