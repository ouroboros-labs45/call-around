"""The caller's first turn always says it is an AI and that the call is recorded, in every language."""
import pytest

from caller.agent import Call, Place
from caller.board import Board
from caller.examples import EXAMPLES
from caller.lines import LANGUAGES

# both words must be in the first line; a new language without an entry here fails the test
DISCLOSE = {
    "hi-IN": (["AI"], ["रिकॉर्ड"]),
    "te-IN": (["AI"], ["రికార్డ్"]),
    "en-IN": (["AI"], ["recorded"]),
}


def test_every_language_has_a_disclosure_check():
    assert set(LANGUAGES) == set(DISCLOSE)


@pytest.mark.parametrize("lang", sorted(LANGUAGES))
@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e.id)
def test_first_turn_says_ai_and_recorded(example, lang):
    call = Call(None, example.brief, Place("x", "Test Place", lang), Board())
    first = call.start().text
    ai, recorded = DISCLOSE[lang]
    assert any(w in first for w in ai), first
    assert any(w in first for w in recorded), first
    # and it comes before anything else is asked: within the first two sentences
    head = " ".join(first.replace("!", ".").replace("।", ".").split(".")[:3])
    assert any(w in head for w in ai) and any(w in head for w in recorded), first
