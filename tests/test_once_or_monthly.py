"""A monthly charge noted as a single payment would be in no total. Beside a rent she trusts "once" only if they said so."""
import pytest

from tests.test_calls import hear
from tests.test_totals import FOOD, ROOM, call, offers


def noted(amount, name="maintenance", per="once"):
    return dict(other_charges=[dict(name=name, amount=amount, per=per)])


@pytest.mark.parametrize("lang, words, english", [
    ("en-IN", "7000 with food, maintenance 1500 a month extra", None), ("en-IN", "7000 with food, maintenance 1500 extra", None),
    ("hi-IN", "7000 खाने के साथ, मेंटेनेंस 1500 महीना अलग", "7000 with food, maintenance 1500 a month extra"), ("te-IN", "7000 భోజనంతో, మెయింటెనెన్స్ 1500 నెలకి అదనం", "7000 with food, maintenance 1500 a month extra")])
def test_a_month_noted_as_once_is_asked_about(lang, words, english):
    c = call(ROOM, 7500, FOOD | dict(price=7000, english=english or words) | noted(1500), dict(english="1500 a month") | noted(1500, per="month"), *[{}] * 6, lang=lang)
    assert hear(c, words).move == "charge_amount" and c.total is None
    hear(c, "1500 a month" if lang == "en-IN" else "1500 महीना" if lang == "hi-IN" else "నెలకి 1500")
    assert c.total == 8500


@pytest.mark.parametrize("words, name", [
    ("9000 with food, maintenance 1500 one time", "maintenance"), ("9000 with food, joining fee 1500", "joining fee"), ("9000 with food, painting 1500 when joining", "painting"),
    ("9000 खाने के साथ, मेंटेनेंस 1500 एक बार", "maintenance"), ("9000 భోజనంతో, మెయింటెనెన్స్ 1500 ఒకసారి", "maintenance")])
def test_what_is_plainly_paid_once_stays_so(words, name):
    c = call(ROOM, 7500, FOOD | dict(price=9000) | noted(1500, name), *[{}] * 6)
    hear(c, words)
    assert c.total == 9000 and [x.per for x in c.separate] == ["once"]


def test_once_as_the_answer_to_our_question():
    c = call(ROOM, 7500, FOOD | dict(price=9000) | noted(1500), noted(1500), noted(1500), *[{}] * 6)
    hear(c, "9000 with food, maintenance 1500 extra")
    assert c._open_line()["move"] == "charge_amount"
    hear(c, "1500, only once")
    assert c.total == 9000 and offers(c)
    c.client.notes = [noted(1500) | dict(price=8500)]
    hear(c, "8500, maintenance 1500 as I said")
    assert [x.per for x in c.separate] == ["once"], "we know it by now"
