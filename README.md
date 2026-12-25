# Call Around

Say once what you need. It phones several places at the same time, in Hindi, Telugu or English, asks each one the same questions, bargains, and tells you who came out best.

**[Play a recorded run](https://ouroboros-labs45.github.io/call-around/)**: four calls about a PG (paying guest) room in Hyderabad.

![The answer page: the place with the lowest agreed price, and how another place's price was used to bargain](docs/answer.png)

It calls only practice places, played by an AI, or a person who has agreed to answer. It has not been connected to a phone line. It never books or pays.

## Run it

You need Python 3.11 or newer.

```bash
git clone https://github.com/ouroboros-labs45/call-around && cd call-around
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python server.py             # plays the recording at http://localhost:8000
```

To make live calls with your own requests, get a key from [dashboard.sarvam.ai](https://dashboard.sarvam.ai):

```bash
cp .env.example .env                   # put your key in .env
LIVE=1 .venv/bin/python server.py
```

One request costs about ₹9. The server stops using Sarvam once it has spent `MAX_RUPEES` (₹20 unless you change it).

You can also answer one of the calls yourself: choose a language under "Answer one call yourself" and open the link it gives you. Use headphones.

## How it stays honest

- Its first sentence says it is an AI and that the call is recorded. It stops when asked.
- You see every question, and what it may say about you, before it calls anyone. You can remove any optional question.
- The language model never writes a sentence about prices or other places. Those are fixed sentences with a blank for the amount.
- It mentions another place's price only if that place stated it plainly on one of these calls, has not taken it back, and it covers the same things (for example, food).
- An amount is written down only if it is in the words that were heard. The final price is always read back. "We'll see" is shown as "Would not promise".
- It declines requests about medicines and emergencies, where a misheard word could hurt someone.

## How it works

| Step | Sarvam model | Code |
|---|---|---|
| Turn your request into questions | `sarvam-105b-conversations` | `caller/brief.py` |
| Listen | `saaras:v4` | `caller/hunt.py` |
| Take notes | `sarvam-105b-conversations` | `caller/agent.py` |
| Judge whether a price was promised | `sarvam-prism` | `caller/agent.py`, `caller/trust.py` |
| Choose what to say next | none, rules only | `caller/agent.py`, `caller/board.py` |
| Speak | `bulbul:v4-flash` | `caller/lines.py` |

## Results

Practice places have a hidden price, lowest price and answers, so the notes can be checked against them. Runs on 25 December 2026:

| Check | PG room | AC repair |
|---|---|---|
| Calls, in text | 16 | 16 |
| First price written down correctly | 15 of 15 | 15 of 15 |
| Answers to questions correct | 45 of 45 | 30 of 30 |
| Extra charges correct | 15 of 15 | 14 of 15 |
| Another place's price mentioned | 8 times, none false | 11 times, none false |

In each set, one place could not help, so the middle three rows count 15 calls. In two PG calls the practice place agreed to less than its hidden lowest price; what was written down matched what it said. One full run with speech, the recording linked above, also got every price right.

```bash
.venv/bin/python -m pytest                        # no key needed
PYTHONPATH=. .venv/bin/python eval/score.py pg 2  # 8 calls in text, about ₹1.50
```

## Limits

- Practice places are easier than real people, and they are told to lower their price when shown a better one. The savings say nothing about real life.
- It has not been tested with a person's voice on a phone line.
- The Hindi and Telugu sentences have not been checked by a native speaker. The English translations are made by a machine and can be wrong.
- Requests other than the two examples work, but have been tried only a few times.
