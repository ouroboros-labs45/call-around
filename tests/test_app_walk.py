"""Checks for fixes found while walking the app as a first-time user."""
from pathlib import Path
from caller import answer
from test_before import brief as make_brief

ROOT = Path(__file__).resolve().parent.parent


def _row(name, outcome="you stopped this call", available=True, clear=False):
    return dict(place=dict(id=name.lower().replace(" ", "_"), name=name, lang="en-IN", phone=""), kind="practice", outcome=outcome, available=available, instead=None, amount=None, amount_text="", first_amount=None, first_text="", came_down=False, covers=[], covers_text="", covers_all=False, clear=clear, firm=False, other_charges="", answers={}, extra_text="", charges_clear=True, to_compare=None, usual=[], went_up_from=None, news=False)


def test_stopped_calls_say_you_stopped_them():
    brief = make_brief()
    got = answer.answer(brief, [_row("Blue Door"), _row("Neem Tree")])
    assert got["title"] == "You stopped the calls before getting a price."
    assert got["detail"] == "Blue Door and Neem Tree can do it."
    assert got["place"] is None


def test_mixed_no_price_keeps_honest_wording():
    brief = make_brief()
    got = answer.answer(brief, [_row("Blue Door", outcome="you stopped this call"), _row("Neem Tree", outcome="would not give a price")])
    assert got["title"] == "No one gave a clear price this time."


def test_panel_closes_on_hashchange():
    src = (ROOT / "app" / "ui.js").read_text()
    assert 'addEventListener("hashchange", close)' in src
    assert 'removeEventListener("hashchange", close)' in src


def test_invite_input_uses_ellipsis():
    css = (ROOT / "app" / "style.css").read_text()
    assert ".invite input" in css and "text-overflow:ellipsis" in css.split(".invite input")[1].split("}")[0]


def test_open_total_plus_has_no_leading_space():
    src = (ROOT / "app" / "before.js").read_text()
    assert 'open_(r).length || !t ? "+" : ""' in src
