"""The fixed school example, from the first button to the saved page."""
import asyncio
import json
import time
from pathlib import Path

import pytest

import server
from caller import hunt
from caller.inquiry import SCHOOL, SCHOOLS, school_page
from caller.search import Search
from tests.test_app import Pretend, folders, web  # noqa: F401
from tests.test_inquiry import CLEAR


def test_first_two_examples_still_send_the_same_requests():
    source = Path("app/app.js").read_text()
    examples = json.loads("[" + source.split("const TRY = [")[1].split("];")[0].strip().rstrip(",") + "]")
    assert examples[:3] == [
        ["A PG room", " in Ameerpet with food from 5 January, around ₹7,500 a month. Ask about the deposit and night timing."],
        ["Geyser repair", " in Kukatpally today. It heats very slowly. Around ₹800, visit charge included."],
        ["School fees", " for class 1 in Kukatpally. Three AI practice schools with made-up fees.", "school"],
    ]


REPLIES = {
    "s1": ["एडमिशन के लिए पच्चीस हज़ार रुपये एक बार", "साठ हज़ार रुपये सालाना", "किताबें और यूनिफ़ॉर्म बारह हज़ार साल का",
           "बस का अठारह हज़ार रुपये साल का", "एक्टिविटी के लिए पाँच हज़ार रुपये सालाना", "सीबीएसई बोर्ड है", "तीस बच्चे", "लगभग आठ प्रतिशत"],
    "s2": ["ఒక్కసారి ఇరవై వేల రూపాయలు", "సంవత్సరానికి యాభై ఐదు వేల రూపాయలు", "పుస్తకాలు, యూనిఫామ్ పది వేల రూపాయలు",
           "రూట్ బట్టి ఉంటుంది, స్కూలుకి రండి", "చిన్న ఛార్జీలు ఉంటాయి, అడ్మిషన్ సమయంలో చెప్తాము", "స్టేట్ బోర్డు", "ముప్పై ఐదు మంది పిల్లలు", "పది శాతం"],
    "s3": ["तीस हज़ार रुपये एक बार", "सत्तर हज़ार रुपये सालाना", "किताबें और यूनिफ़ॉर्म 15000 साल का, और ट्यूशन 25000 प्रति टर्म",
           "बीस हज़ार रुपये सालाना", "कोई और चार्ज नहीं है", "आईसीएसई बोर्ड है", "पच्चीस बच्चे", "लगभग दस प्रतिशत"],
}


class Schools(Pretend):
    """Each practice school must reach its first reply before any can carry on."""
    def __init__(self):
        super().__init__()
        self.first = asyncio.Barrier(3)

    async def chat(self, messages, schema=None, **kw):
        if schema:
            state = json.loads(messages[1]["content"])
            words = state["Their latest words"]
            note = dict.fromkeys(schema["required"]) | dict(available="yes", price=9000)
            for i, question in enumerate(SCHOOL.asks, 1):
                if state["Assistant's last line"] in question.ask.values():
                    note[f"answer_{i}"] = words
            if "प्रति टर्म" in words:
                note["answer_2"] = "25000 per term"
                note["answer_3"] = "15000 a year"
            if "सीबीएसई" in words:
                note["answer_6"] = "CBSE"
                note["english"] = "It is CBSE"
            if "యాభై" in words:
                note["english"] = "55000 a year"
            return json.dumps(note)
        assert "You never give a price on the phone." not in messages[0]["content"]
        school = next(s for s in SCHOOLS if s.place.name in messages[0]["content"])
        turn = len(messages) // 2
        if turn == 1:
            await asyncio.wait_for(self.first.wait(), 3)
            return "అవును, అడ్మిషన్లు ఉన్నాయి" if school.place.id == "s2" else "हाँ, एडमिशन खुले हैं"
        return REPLIES[school.place.id][turn - 2]


def test_school_calls_and_reload(web, monkeypatch):
    monkeypatch.setattr(server.app.state, "sarvam", Schools())
    monkeypatch.setattr(hunt.TextLine, "say", quick_say)
    first = web.post("/api/searches/school").json()
    url = "/api/searches/" + first["id"]
    assert first["find_out"] and len(first["plan"]["asks"]) == 8
    ids = [s.place.id for s in SCHOOLS]
    assert [s["id"] for s in first["practice"]] == ids
    assert "25000 once" not in json.dumps(first)
    assert web.put(url + "/saved", json={"places": []}).status_code == 409
    assert web.post(url + "/calls", json=dict(practice=ids, people=[dict(name="A", lang="en-IN")])).status_code == 422
    assert web.post(url + "/calls", json=dict(practice=ids[:1])).status_code == 422
    assert web.post(url + "/calls", json=dict(practice=ids, spoken=True)).status_code == 422
    assert web.post(url + "/calls", json=dict(practice=ids)).json()["busy"]
    assert web.post(url + "/nudge", json=dict(text="Ask for less")).status_code == 422
    end = time.monotonic() + 6
    while (result := web.get(url).json())["busy"] and time.monotonic() < end:
        time.sleep(.02)
    assert result["step"] == "result"
    assert not result["best"] and not result["summary"]
    for card in result["rounds"][0]["calls"]:
        assert card["outcome"] == "answered" and not card["link"]
        ours = [l for l in card["lines"] if l["who"] == "us"]
        assert [l["move"] for l in ours] == ["open_practice", *["ask:" + q.label for q in SCHOOL.asks], "bye"]
        assert all(not l["rival"] and not l["offer"] for l in ours)
        assert [l["text"] for l in ours[1:-1]] == [q.ask[l["lang"]] for q, l in zip(SCHOOL.asks, ours[1:-1])]
    page = result["before"]
    assert page["mode"] == "find_out"
    assert [f["first_year"] for f in page["files"]] == [120000, None, None]
    for file, fees in zip(page["files"], [[25000, 60000, 12000, 18000, 5000], [20000, 55000, 10000, None, None], [30000, None, 15000, 20000, 0]]):
        assert [i["amount"] for i in file["items"][:5]] == fees
        assert all(i["state"] == "answered" for i in file["items"][5:])
    assert page["files"][1]["missing"] == ["Transport", "Other yearly charges"]
    assert page["files"][1]["items"][3]["state"] == "dodged"
    tuition = page["files"][2]["items"][1]
    assert tuition["state"] == "changed" and tuition["before"] == REPLIES["s3"][1] and tuition["after"] == "ट्यूशन 25000 प्रति टर्म"
    server.open_searches[first["id"]] = Search.load(server.open_searches[first["id"]].folder)
    assert web.get(url).json() == result
    assert web.post(url + "/again", json=dict(target=500, places=ids)).status_code == 422


async def quick_say(self, text):
    self._last = text


def test_browser_cannot_switch_a_normal_search(web):
    s = web.post("/api/searches", json=dict(request="School fees", find_out=True, mode="find_out")).json()
    assert not s["find_out"] and s["step"] == "details"
    url = "/api/searches/" + s["id"]
    ready = web.put(url + "/details", json=s["details"] | dict(find_out=True, place_type="school")).json()
    assert not ready["find_out"] and ready["plan"]["bargains"]


@pytest.mark.parametrize("words", ["about 15000", "15000 to 22000", "no, 5000", "25000 a term", "5000 plus 100", "5000 per trip", "10,20", "लगभग 5000", "25000 प्रति टर्म", ""])
def test_unclear_fee_keeps_the_words_without_a_total(words):
    row = dict(place=dict(id="s1"), answers=CLEAR | {"Transport": words})
    f = school_page(SCHOOL, [row], terms_per_year=None)["files"][0]
    assert f["first_year"] is None and f["items"][3]["state"] == ("unclear" if words else "not said") and f["items"][3]["text"] == words


def test_restart_while_ringing_keeps_all_three_schools():
    s = Search.school()
    s.start(Pretend(), [p.place.id for p in s.practice], [])
    s.save()
    result = Search.load(s.folder).view()
    assert result["step"] == "result" and len(result["before"]["files"]) == 3
    assert all("closed" in f["outcome"] and f["first_year"] is None for f in result["before"]["files"])

def test_a_broken_call_still_has_a_page(monkeypatch):
    class Broken(Schools):
        async def chat(self, messages, schema=None, **kw):
            if not schema and len(messages) == 4 and SCHOOLS[1].place.name in messages[0]["content"]:
                raise ConnectionError("the call broke")
            return await super().chat(messages, schema, **kw)

    async def go():
        s = Search.school()
        s.start(Broken(), [p.place.id for p in s.practice], [])
        s.hunt.real_time = False
        await s.run()
        files = Search.load(s.folder).view()["before"]["files"]
        assert files[1]["outcome"] == "the call broke" and files[1]["first_year"] is None
        assert files[0]["first_year"] == 120000 and files[2]["items"][1]["state"] == "changed"
    asyncio.run(go())

@pytest.mark.parametrize("first, amount", [("एडमिशन फ़ीस 25000 एक बार है", 25000), ("रजिस्टर देखकर बताती हूँ", 20000)])
@pytest.mark.parametrize("question", ["कौन सी क्लास?", "Which class?", "Who is calling?"])
def test_repeat_or_clarification_and_question_back(first, amount, question):
    from caller.agent import Call, Place
    from caller.board import Board
    from tests.test_calls import Fake

    c = Call(Fake(dict(available="yes"), dict(answer_1=first), dict(answer_1=str(amount), answer_2="60000"),
                  dict(answer_3="12000"), {}, dict(answer_4="18000")),
             SCHOOL.brief(), Place("s1", "Sunrise", "hi-IN"), Board(), practice=True)
    c.start()

    async def go():
        for reply in ["Yes", first, f"एडमिशन {amount} और ट्यूशन 60000 साल की है", "12000"]:
            await c.hear(reply)
        line = await c.hear(question)
        assert c.history[-1]["move"] == "ask:Transport"
        if question == "Who is calling?":
            assert line.text != SCHOOL.asks[3].ask["hi-IN"]
        await c.hear("18000")
    asyncio.run(go())
    assert not c.facts.changed
    assert c.facts.answers["Transport"] == "18000"
    from caller.inquiry import reading
    assert reading("Admission fee", c.facts.answers["Admission fee"]) == ("answered", (amount, "once"))


@pytest.mark.parametrize("index, replies, english, total", [
    (0, [
        "Admission fee 25000 rupees है, बस एक बार देनी होगी।",
        "Yearly tuition fee 60000 rupees है।",
        "Books और uniform के लिए साल के 12000 rupees लगेंगे।",
        "Transport का साल का 18000 rupees है।",
        "हाँ, activities के लिए साल के 5000 rupees लगेंगे।",
        "हमारा स्कूल CBSE board follow करता है।",
        "एक class में 30 बच्चे होते हैं।",
        "अगले साल fees लगभग 8 percent बढ़ सकती है।",
    ], [
        "The admission fee is 25000 rupees, payable only once.",
        "The yearly tuition fee is 60000 rupees.",
        "Books and uniform will cost 12000 rupees for the year.",
        "Transport costs 18000 rupees a year.",
        "Yes, activities will cost 5000 rupees a year.",
        "Our school follows the CBSE board.",
        "There are 30 children in a class.",
        "Fees may rise by about 8 percent next year.",
    ], 120000),
    (1, [
        "అడ్మిషన్ ఫీజు ఒక్కసారి 20000 rupees కట్టాలి అండి.",
        "సంవత్సరానికి tuition fee 55000 rupees అండి.",
        "books మరియు uniform కి సంవత్సరానికి 10000 rupees అవుతుంది అండి.",
        "అది route ని బట్టి ఉంటుంది అండి, ఒకసారి school కి రండి చెబుతాము.",
        "చిన్న చిన్న charges ఉంటాయి అండి, admission టైమ్‌లో చెప్తాము.",
        "మాది State board అండి.",
        "ఒక క్లాసులో 35 మంది పిల్లలు ఉంటారు అండి.",
        "వచ్చే ఏడాది 10 percent పెరుగుతుంది అండి.",
    ], [
        "You pay the admission fee of 20000 rupees once.",
        "The tuition fee is 55000 rupees per year.",
        "Books and uniform cost 10000 rupees a year.",
        "It depends on the route. Come to the school and we will tell you.",
        "There are small charges. We will tell you at admission.",
        "We follow the State board.",
        "There are 35 children in a class.",
        "It will increase by 10 percent next year.",
    ], None),
    (2, [
        "Admission fee 30000 rupees है, बस एक बार देनी होगी।",
        "Tuition fee साल की 70000 rupees है।",
        "Books और uniform का साल का 15000 rupees होगा।",
        "Transport का साल का 20000 rupees है।",
        "नहीं, और कोई yearly charges नहीं हैं।",
        "हमारा स्कूल ICSE board follow करता है।",
        "एक class में 25 बच्चे होते हैं।",
        "अगले साल fees लगभग 10 percent बढ़ सकती है।",
    ], [
        "The admission fee is 30000 rupees, payable only once.",
        "The tuition fee is 70000 rupees a year.",
        "Books and uniform will cost 15000 rupees a year.",
        "Transport costs 20000 rupees a year.",
        "No, there are no other yearly charges.",
        "Our school follows the ICSE board.",
        "There are 25 children in a class.",
        "Fees may rise by about 10 percent next year.",
    ], 135000),
])
def test_school_replies_with_an_old_note(index, replies, english, total):
    from caller.agent import Call
    from caller.board import Board
    from tests.test_calls import Fake

    notes = [dict(available="yes")]
    for i, (words, gloss) in enumerate(zip(replies, english), 1):
        notes.append({"answer_1": replies[0], f"answer_{i}": words, "english": gloss})
    place = SCHOOLS[index].place
    call = Call(Fake(*notes), SCHOOL.brief(), place, Board(), practice=True)
    call.start()

    async def go():
        for words in ["Yes", *replies]:
            await call.hear(words)
    asyncio.run(go())
    assert not call.facts.changed
    row = dict(place=dict(id=place.id), answers=call.facts.answers, moments=call.facts.moments)
    file = school_page(SCHOOL, [row], terms_per_year=None)["files"][0]
    assert file["first_year"] == total
    assert file["missing"] == ([] if total else ["Transport", "Other yearly charges"])
    assert [item["english"] for item in file["items"][5:]] == english[5:]
    if not total:
        assert [item["english"] for item in file["items"][3:5]] == english[3:5]


@pytest.mark.parametrize("label, words, gloss", [
    ("Admission fee", "Admission fee 25000 rupees है, बस एक बार देनी होगी।", "It is 30000 rupees once."),
    ("Class size", "एक class में 30 बच्चे होते हैं।", "There are 35 children."),
    ("Other yearly charges", "नहीं, और कोई yearly charges नहीं हैं।", "There are no other charges except 5000."),
    ("Tuition fee", "हज़ार रुपये", "The tuition fee is 60000 rupees a year."),
    ("Fee rise next year", "अगले साल fees लगभग 8 percent बढ़ सकती है।", "Fees could rise by 10 percent."),
])
def test_wrong_number_in_english_is_unclear(label, words, gloss):
    row = dict(place=dict(id="s1"), answers={label: words}, moments={"reply:" + label: dict(english=gloss)})
    item = next(i for i in school_page(SCHOOL, [row])["files"][0]["items"] if i["label"] == label)
    assert item["state"] == "unclear" and not item["english"]


def test_school_page_shows_english_without_a_language_button():
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("needs node")
    row = dict(place=dict(id="s1", name="Sunrise"), answers=CLEAR | {
        "Class size": "एक class में 30 बच्चे होते हैं।", "Fee rise next year": "अगले साल 8 percent बढ़ सकती है।",
        "Tuition fee": "25000 प्रति टर्म",
    }, moments={"reply:Class size": dict(english="There are 30 children."),
                "reply:Fee rise next year": dict(english="It will rise by 10 percent.")},
        changed=[dict(what="Tuition fee", before="साल का 70000", after="25000 प्रति टर्म")])
    page = school_page(SCHOOL, [row])
    script = """
    globalThis.window = globalThis;
    globalThis.matchMedia = () => ({matches: true});
    globalThis.localStorage = {};
    globalThis.location = {hash: ""};
    globalThis.Element = {prototype: {}};
    const el = tag => ({tag, children: [], dataset: {}, click: null, setAttribute(k, v) { this[k] = v },
        append(...kids) { this.children.push(...kids) }, replaceChildren(...kids) { this.children = kids },
        scrollIntoView() {}, addEventListener(k, fn) { this[k] = fn }});
    globalThis.document = {createElement: el, createTextNode: String, getElementById: () => null};
    const {findOut} = await import("./app/before.js");
    const box = findOut({before: PAGE}, {});
    box.children[0].children[1].click();
    console.log(JSON.stringify(box));
    """
    result = subprocess.run(["node", "--input-type=module", "-e", script.replace("PAGE", json.dumps(page))],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr[-600:]
    assert "There are 30 children." in result.stdout
    assert "70,000" in result.stdout and "25,000" in result.stdout
    assert "10 percent" not in result.stdout and "Not clear" in result.stdout
    assert not any("\u0900" <= c <= "\u0d7f" for c in result.stdout)


@pytest.mark.parametrize("note, words", [
    ("25000 a year", "Admission fee 25000 rupees a year"),
    ("60000", "Yearly tuition fee 60000 rupees है।"),
])
def test_only_a_different_admission_fee_counts_as_a_change(note, words):
    from caller.agent import Call
    from caller.board import Board
    from tests.test_calls import Fake

    first = "Admission fee 25000 rupees है, बस एक बार देनी होगी।"
    call = Call(Fake(dict(available="yes"), dict(answer_1=first), dict(answer_1=note, answer_2=words)),
                SCHOOL.brief(), SCHOOLS[0].place, Board(), practice=True)
    call.start()

    async def go():
        for reply in ["Yes", first, words]:
            await call.hear(reply)
    asyncio.run(go())
    assert not call.facts.changed
    assert call.facts.answers["Admission fee"] == first


def test_hindi_books_word_pustaken_is_not_treated_as_a_hedge():
    from caller.inquiry import reading
    assert reading("Books and uniform", "पुस्तकें और यूनिफ़ॉर्म साल के 12000 रुपये हैं।",
                   "Books and uniform are 12000 rupees a year.") == ("answered", (12000, "year"))


def test_school_fee_period_change_with_same_amount_is_marked_changed():
    from caller.inquiry import school_file
    row = dict(
        place=dict(id="s3", name="Lotus International"),
        outcome="answered",
        answers={"Tuition fee": "60000 a term"},
        changed=[dict(what="Tuition fee", before="60000 a year", after="60000 a term")],
        moments={},
    )
    f = school_file(SCHOOL, row)
    tuition = next(i for i in f["items"] if i["label"] == "Tuition fee")
    assert tuition["state"] == "changed" and tuition["first_fee"] == (60000, "year") and tuition["last_fee"] == (60000, "term")


def _heard(label, words, english, noted):
    """One real reply from 27 December, asked about in a call. `noted`: whether the model's notes had the answer."""
    from caller.agent import Call
    from caller.board import Board
    from tests.test_calls import Fake

    asks = [a.label for a in SCHOOL.asks]
    notes = [dict(available="yes")] + [{f"answer_{i}": "x", "english": "x"} for i in range(1, asks.index(label) + 1)]
    notes.append(({f"answer_{asks.index(label) + 1}": words} if noted else {}) | {"english": english})
    call = Call(Fake(*notes), SCHOOL.brief(), SCHOOLS[0].place, Board(), practice=True)
    call.start()

    async def go():
        for said in ["Yes"] + ["x"] * asks.index(label) + [words]:
            await call.hear(said)
    asyncio.run(go())
    row = dict(place=dict(id="s1"), answers=call.facts.answers, moments=call.facts.moments)
    return next(i for i in school_page(SCHOOL, [row])["files"][0]["items"] if i["label"] == label)


BUS = "Transport का साल का 18000 rupees है।"


def test_a_clear_fee_the_notes_missed_is_still_read():
    item = _heard("Transport", BUS, BUS, noted=False)
    assert (item["state"], item["amount"], item["per"]) == ("answered", 18000, "year")


@pytest.mark.parametrize("words, english", [
    ("साल का 18000 rupees है।", "It is 18000 rupees a year."),                                   # which fee?
    ("Transport करीब 18000 rupees साल का है।", "Transport is about 18000 rupees a year."),
    (BUS, "Transport is 8000 rupees a year."),
    ("Transport route पर depend करता है।", "Transport depends on the route."),
])
def test_an_unclear_fee_the_notes_missed_stays_without_an_amount(words, english):
    assert _heard("Transport", words, english, noted=False)["amount"] is None


@pytest.mark.parametrize("words", ["नहीं, कोई और yearly charges नहीं हैं।", "नहीं, और कोई yearly charges नहीं हैं।"])
def test_no_other_charges_in_hindi_is_nothing_to_pay(words):
    item = _heard("Other yearly charges", words, "No, there are no other yearly charges.", noted=True)
    assert (item["state"], item["amount"]) == ("answered", 0)


def test_class_size_is_shown_when_the_translation_is_hindi_again():
    words = "एक class में 30 बच्चे होते हैं।"
    assert _heard("Class size", words, words, noted=True)["english"] == "30 children"
