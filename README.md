# Call Around

Tell it what you need. It phones several places at the same time, in Hindi, Telugu or English, asks each one the same questions, bargains, and tells you which gave the best price.

The places are simulated: an AI plays each one, with a real voice that is really transcribed. A person can answer one of the calls from a browser. It is not connected to a phone line, and it does not book or pay.

**[Play a recorded run](https://ouroboros-labs45.github.io/call-around/)**: four calls about a PG (paying guest) room in Hyderabad.

The English translations in the recording were corrected by hand. The voices and the original words are unchanged.

![The answer page: the best price, and how a price from one call was used to lower another](docs/answer.png)

## Run it

You need Python 3.11 or newer.

```bash
git clone https://github.com/ouroboros-labs45/call-around && cd call-around
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python server.py             # plays the recording at http://localhost:8000
```

To try your own request on simulated places, get a key from [dashboard.sarvam.ai](https://dashboard.sarvam.ai):

```bash
cp .env.example .env                   # put your key in .env
LIVE=1 .venv/bin/python server.py
```

One request, four spoken calls of about 90 seconds, costs about ₹9. The server stops using Sarvam once it has spent `MAX_RUPEES` (₹20 unless you change it).

You can also answer one of the calls yourself: choose a language under "Answer one call yourself", choose "Review the calls", open your phone in a new tab, choose "Pick up", then go back and start the calls. Use headphones. Recordings are saved in `runs/` on your computer, and your voice goes to Sarvam to be transcribed.

### Search places

You can look up real places near you. This is separate from the calls: nothing it finds is phoned, and real places are never shown next to simulated ones. For now it runs in the terminal.

```bash
.venv/bin/pip install duckdb
.venv/bin/python scripts/get_places.py                     # about 15 MB, no account needed
.venv/bin/python -m caller.places "PG room" Ameerpet
```

It covers a rectangle around Hyderabad only, and the numbers are not verified. Up to 10 places are shown, sorted by how well they match, rough distance from the middle of the area, and how sure the source is that they exist. Doubtful or old entries are marked "may be out of date". Places that look like pharmacies or hospitals are left out, and searches for medicines are refused.

The list comes from [Overture Maps](https://docs.overturemaps.org/attribution/), with data from Meta, Microsoft, Foursquare and others. Only Indian mobile numbers and Hyderabad landlines are kept. The list stays on your computer in `data/`, which git ignores. Many of the numbers are someone's own mobile, so please do not publish it.

## How it stays honest

These are rules in code, with tests:

- The first sentence says it is an AI and that the call is recorded.
- You see the questions, and what it may say about you, before any call. You can remove the optional ones.
- Sentences about prices and other places are fixed, with a blank for the amount. A language model writes only short replies to questions about you, from what you agreed to share.
- Another place's price is used only if that place stated it plainly on one of these calls, has not taken it back, and it covers the same things, such as food.
- An amount is written down only if it was in the words heard. The final price is read back. Without a clear yes that passes a second check, it is shown as "Would not promise".
- Requests about medicines and emergencies are declined, because a misheard word could hurt someone. The medicine check in code is a list of words, so it can miss names. For a request, a model checks as well.

Models still decide what a sentence means, so a misheard or misread answer can get through. That is why the recordings are there to check.

## How it works

| Step | Sarvam model | Code |
|---|---|---|
| Turn your request into questions | `sarvam-105b-conversations` | `caller/brief.py` |
| Turn speech into text | `saaras:v4` | `caller/hunt.py` |
| Take notes | `sarvam-105b-conversations` | `caller/agent.py` |
| Judge whether a price was promised | `sarvam-prism` | `caller/agent.py`, `caller/trust.py` |
| Choose what to say next | none, rules only | `caller/agent.py`, `caller/board.py` |
| Speak | `bulbul:v4-flash` | `caller/lines.py` |

## Results

Each simulated place has a hidden price and hidden answers, so what was written down can be compared with them. On 25 December 2026 we ran 24 text calls for each example, with random places. In each set two places could not help, which leaves 22 calls with prices. Eight earlier calls for each example were used to find and fix mistakes, and are not counted.

| Passed the number check | PG room | AC repair |
|---|---|---|
| First price | 22 of 22 | 22 of 22 |
| Answers to the questions | 66 of 66 | 44 of 44 |
| Extra charges | 22 of 22 | 21 of 22 |

The first price had to be exactly right. An answer or extra charge passed if it was written down and contained every number in the hidden one, such as an amount, days or a time. The check does not look at wording or at extra numbers, so "included" would pass for "separate".

It mentioned another place's price 27 times. Each time, the amount matched a firm price written down from that place's call, for the same things.

The simulated places are told to lower their price when shown a better one, so the savings here say nothing about real life.

```bash
.venv/bin/python -m pytest                          # no key needed
PYTHONPATH=. .venv/bin/python eval/score.py pg 2 6  # 8 calls, about ₹2; use ac for AC repair
```

## Limits

- Simulated places are easier to talk to than real people. It has not been tested on a phone line.
- The Hindi and Telugu sentences have not been checked by a native speaker, and the English translations can be wrong.
- Requests other than the two examples have been tried only a few times.
