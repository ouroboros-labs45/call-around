# PG caller

Say once what room you need. It phones the PG owners for you, in their language, asks the same questions of each, bargains, and gives you one list to choose from.

> "PG near Ameerpet under 7500 with food. I'm a student, moving in on 5 January. Ask if there is wifi."

It then calls four owners **at the same time**. A real price from one call is used to bargain in another. At the end you can press Play and hear each owner say their price.

Built for the Sarvam Year-End Hackathon, track: Stop Procrastinating.

## Try it

You need Python 3.11 or newer and a key from [dashboard.sarvam.ai](https://dashboard.sarvam.ai).

```bash
git clone https://github.com/ouroboros-labs45/pg-caller && cd pg-caller
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env          # put your key in .env
.venv/bin/python server.py    # open http://localhost:8000
```

No real person is phoned. The four owners are pretend, but their voices and the transcription of what they say are real. One search costs about ₹8 to ₹10, and the server stops at `MAX_RUPEES`.

To play an owner yourself, choose a language under "Answer one call yourself", open the owner's phone in another tab, and pick up. Use headphones.

## It cannot make up a price

An AI that bargains is only useful if it is honest, so these are rules in code, not requests in a prompt:

- **Every sentence about money or another PG is a fixed line** with a blank for the amount. The language model never writes one.
- **The amount comes from the quote board.** It must be another owner's current, clearly given price, for the same thing (with food or without).
- **A price counts only if the owner said that number.** Anything the model notes that is not in the transcript is thrown away.
- **"We'll see" is not a yes.** Sarvam Prism judges whether the owner committed. If not, the list says "Not promised".
- **A price taken back is dropped**, and so is one from a PG that turns out to be full. Silence is never a yes.
- It says it is an AI and that the call is recorded in its first line, stops when asked, and never books or pays.

## How it works

```
your request ──> brief ──> 4 calls at once ──> ranked list with recordings
                             │    ▲
              owner's words  │    │ next line
                             ▼    │
        saaras:v4 ─> sarvam-105b-conversations ─> checks and rules in code ─> bulbul:v4-flash
        (listens)        (takes notes)                    │    ▲               (speaks)
                                                          ▼    │
                                              quote board shared by all calls
                                              (sarvam-prism: did they commit?)
```

| File | Job |
|---|---|
| `caller/agent.py` | One call: notes, checks, next move |
| `caller/board.py` | Which prices may be mentioned to whom |
| `caller/lines.py` | Every fixed line, in Hindi, Telugu and English |
| `caller/money.py` | Finds amounts in any script: `७५००`, `साढ़े 7 हज़ार`, `nine thousand` |
| `caller/hunt.py` | Runs calls together; pretend owner or a person at a microphone |
| `caller/sarvam.py` | Sarvam APIs, rate limits, spending limit |

## Tests

```bash
.venv/bin/python -m pytest                     # rules, no key needed
PYTHONPATH=. .venv/bin/python eval/score.py 2  # 8 random pretend owners in text, marked against their hidden facts
PYTHONPATH=. .venv/bin/python eval/try_voice.py  # 4 spoken calls at once
```


Results on 25 December 2026, with pretend owners:

| Check | Result |
|---|---|
| Text calls, first 32 | First price, deposit, electricity and night timing right in all 28 calls where a room was free. Two calls ended early because a late "no" was heard as "no room". |
| Same first 32 | 20 mentions of another PG's price, none of them false. |
| Text calls, 8 new ones after fixes | Every fact right, 5 mentions of another PG's price, none false, average ₹514 a month off. |
| Spoken calls, 4 at once in 3 languages | All notes right. Three owners agreed a lower price. The fourth would not commit and was marked "not fixed". |

After these runs, a code review found 12 problems, among them that a price an owner took back could still be quoted to others. All are fixed and have tests that use a stand-in for Sarvam. **The paid runs above have not been repeated since those fixes.**

Pretend owners are easier than real ones, and they are told to come down when shown a better offer, so the savings say nothing about real life yet.

## Not done yet

- Real phone calls. That needs a phone number and identity check on Sarvam, and we will only call people who have agreed to it.
- The Hindi and Telugu lines need a check by native speakers.
