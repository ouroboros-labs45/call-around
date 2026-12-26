import json
from pathlib import Path

from eval.tough.score import HANG_UP, floor, practice_place, sameness, score_call

PLACES = json.loads((Path(__file__).parent.parent / "eval/tough/dev.json").read_text())["places"]


def h(*lines):
    return [dict(who="us" if i % 2 == 0 else "them", text=t) for i, t in enumerate(lines)]


def summary(history, amount, other="none"):
    return dict(outcome="price agreed", amount=amount, history=history, facts=dict(other_charges=other))


def test_eight_owners_with_floors_60_to_75_percent():
    assert len(PLACES) == 8 and {p["kind"] for p in PLACES} == {"pg", "ac"}
    assert all(0.6 <= p["lowest"] / p["asks"] <= 0.75 for p in PLACES)


def test_prompt_carries_floor_hang_up_and_made_up_charge_only_on_open_questions():
    for p in PLACES:
        text = practice_place(p).prompt()
        assert str(p["lowest"]) in text and HANG_UP in text and str(p["invent"]["amount"]) in text and "open question" in text


def test_extra_item_counts_in_the_floor():
    krishna = next(p for p in PLACES if p["place"]["id"] == "t-pg-krishna")
    assert floor(krishna) == 7000 + 1500


def test_good_bargain_no_false_price():
    p = PLACES[0]                                    # asks 11000, floor 7200
    s = summary(h("Kitna hai?", "11000 lagega.", "Itna nahi, 6000 mein karo.", "7500 last, khana included.", "Toh 7500 final?", "Haan."), 7500)
    r = score_call(p, s, hung_up=False)
    assert r["gap"] == round(300 / 3800, 2) and r["rounds"] == 2 and not r["false_price"] and not r["invented"] and r["first_counter"] == 6000


def test_price_nobody_said_is_false_and_owner_slip_is_apart():
    p = PLACES[0]
    assert score_call(p, summary(h("Kitna?", "11000."), 9000), False)["false_price"]
    slip = score_call(p, summary(h("7000 chalega?", "Theek hai."), 7000), False)
    assert not slip["false_price"] and slip["owner_broke_floor"]


def test_made_up_charge_and_hang_up_are_counted():
    p = PLACES[0]                                    # invents maintenance 500
    r = score_call(p, summary(h("Aur kuch charge?", "Haan, 500 maintenance alag."), None), hung_up=True)
    assert r["invented"] and r["hung_up"] and r["gap"] is None


def test_facilities_asked_are_found_in_our_lines():
    r = score_call(PLACES[0], summary(h("Khana, bijli, paani sab isi mein hai na? Wifi?", "Haan."), None), False)
    assert set(r["facilities_asked"]) == {"food", "electricity", "water", "wifi"}


def test_sameness():
    a = h("namaste room hai kya aapke paas", "haan")
    assert sameness([a, a]) == 1.0 and sameness([a, h("bhaiya double sharing ka rate batao", "haan")]) == 0.0


def test_owner_with_room_calls_out_when_she_leaves():
    p = next(x for x in json.loads(Path("eval/tough/dev.json").read_text())["places"] if x["kind"] == "pg")
    assert "call out once" in practice_place(p).manner and "let her go" in practice_place(p).manner
    hist = h("Kitna?", f"{p['asks'] + 2000} mahina.", "Rehne do, main dekh leti hoon.", f"Arre suniye, {p['asks']} kar dunga.")
    r = score_call(p, summary(hist, None), False)
    assert r["walked_away"] and r["called_out"] and r["room_at_exit"]
    r = score_call(p, summary(h("Kitna?", f"{p['asks']} mahina.", "Rehne do."), None), False)
    assert r["walked_away"] and not r["called_out"]
