# Call Around

Tell it what you need. It phones several places at the same time, in Hindi, Telugu or English, asks each one the same questions, bargains, and tells you which gave the best price.

The places are simulated: an AI plays each one, with a real voice that is really transcribed. A person can answer one of the calls from a browser. It is not connected to a phone line, and it does not book or pay.

**[Play a recorded run](https://ouroboros-labs45.github.io/call-around/)**: four calls about a PG (paying guest) room in Hyderabad.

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

You can also answer one of the calls yourself: choose a language under "Answer one call yourself" and open the link it gives you in another tab. Use headphones. Recordings are saved in `runs/` on your computer, and your voice goes to Sarvam to be transcribed.

## How it stays honest

These are rules in code, with tests:

- The first sentence says it is an AI and that the call is recorded.
- You see the questions, and what it may say about you, before any call. You can remove the optional ones.
- Sentences about prices and other places are fixed, with a blank for the amount. A language model does not write them.
- Another place's price is used only if that place stated it plainly on one of these calls, has not taken it back, and it covers the same things, such as food.
- An amount is written down only if it was in the words heard. The final price is read back, and without a clear yes it is shown as "Would not promise".
- Requests about medicines and emergencies are declined, because a misheard word could hurt someone.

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

Each simulated place has a hidden price and hidden answers, so what was written down can be compared with them. These are text calls with random places, on 25 December 2026. In each set one place of 16 could not help, which leaves 15 calls with prices.

| Written down the same as the hidden truth | PG room | AC repair |
|---|---|---|
| First price | 15 of 15 | 15 of 15 |
| Answers to the questions | 45 of 45 | 30 of 30 |
| Extra charges | 15 of 15 | 14 of 15 |

It mentioned another place's price 19 times. Each time, that place had really given that price for the same things.

The simulated places are told to lower their price when shown a better one, so the savings here say nothing about real life.

```bash
.venv/bin/python -m pytest                          # no key needed
PYTHONPATH=. .venv/bin/python eval/score.py pg 4 2  # the 16 PG calls above, about ₹4; use ac for AC repair
```

## Limits

- Simulated places are easier to talk to than real people. It has not been tested on a phone line.
- The Hindi and Telugu sentences have not been checked by a native speaker, and the English translations can be wrong.
- Requests other than the two examples have been tried only a few times.
