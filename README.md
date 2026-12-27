# Call Around

**Say what you need once. Call Around calls several places at the same time, asks them all the same questions, and uses each one's price to bring the others down while the calls are still running.**

[Live Demo (Interactive Replay)](https://ouroboros-labs45.github.io/call-around/) · [15s Demo Video (YouTube)](https://youtu.be/mE9EygWyiDQ) · [How It Works](#how-it-works) · [Run Locally](#run-it) · [Evaluation Results](#results)

---

Tell it what you need—by typing or voice dictation. It calls several places in parallel across **10 Indian languages plus English** (**Hindi, Telugu, Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Odia, and English**), switching language mid-call automatically if the other side replies in another. It asks every place the same questions, bargains strictly with confirmed quotes from sibling calls, and compares the final offers side by side.

It is an app you run on your own computer. Two kinds of owner can answer:

- **Practice owners**, played by an AI, in writing. Their prices are made up. They are for trying your request out.
- **Real people, by link.** Someone opens a one-time link in a browser and takes the call by voice, as the owner.

It is not connected to a phone line, and it does not book or pay. You can also look up real places near you and save them, to ring yourself.

**Live demo:** [ouroboros-labs45.github.io/call-around](https://ouroboros-labs45.github.io/call-around/) — interactive replay of 5 practice calls about a PG (paying guest) room in Hyderabad, with live captions, cross-call bargaining, and playable voice clips.

**Demo video (15s live run with Hindi & Telugu voices):** [Watch on YouTube](https://youtu.be/mE9EygWyiDQ)

The English translations in the recording were corrected by hand. The voices and the original words are unchanged.

![The answer page: the best price, and how a price from one call was used to lower another](docs/answer.png)

## How it works

Sarvam powers the entire conversation loop—dictation, briefing, live streaming speech-to-text, mid-call language detection, structured note-taking, firm-commitment verification, and streaming speech synthesis—while deterministic code governs every bargaining move so the agent can never invent a price.

| Step | Sarvam product / model | Code |
|---|---|---|
| Dictate your request by voice | Sarvam Dictate live, in Latin letters (`saaras:v4` if it fails) | `caller/dictate.py`, `caller/sarvam.py` |
| Read a quote you already have | Sarvam Document AI (Extract) | `caller/bill.py` |
| Turn your request into questions | `sarvam-105b-conversations` | `caller/brief.py` |
| Turn call speech into text & detect language | `saaras:v4` (`codemix`, auto language switch) | `caller/person.py`, `caller/switch.py` |
| Keep a search, its rounds and its result | none | `caller/search.py` |
| Take structured notes | `sarvam-105b-conversations` | `caller/agent.py` |
| Judge whether a price was promised | `sarvam-prism` | `caller/agent.py`, `caller/trust.py` |
| Play practice owners (separate model) | `gemma4` (Sarvam Token Factory) | `caller/practice.py`, `caller/sarvam.py` |
| Choose what to say next | none, deterministic rules only | `caller/agent.py`, `caller/board.py` |
| Speak in 11 languages | `bulbul:v4-flash` (streaming TTS) | `caller/lines.py`, `caller/tongues.py` |

## Run it

You need Python 3.11 or newer.

```bash
git clone https://github.com/ouroboros-labs45/call-around && cd call-around
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python server.py             # http://localhost:8000, with the recording under "Hear a recorded run"
```

For your own requests, get a key from [dashboard.sarvam.ai](https://dashboard.sarvam.ai):

```bash
cp .env.example .env                   # put your key in .env, and set LIVE=1
.venv/bin/python server.py             # the app at http://localhost:8000
```

1. Type or dictate what you need. It comes back as one sentence: tap any part to change it.
2. Tap **Call 5 places**. Those are practice owners; under **Change** you can pick others, or add a call link for a real person.
3. Already have a price? Tap **I already have a quote** and type it, or add a photo or one-page PDF of the bill. You check what was read before it is kept. The file goes to Sarvam to be read and the app does not store it. The caller uses it in the bargaining as a quote you already have, and compares it only if it says it covers the same things. It never says who gave it.
4. Watch the prices come down live. The lower a price tag hangs, the lower the price. Tap one to follow that call, send mid-call nudges, and tap **Listen** to hear it. Tap **Show in English letters** to read one line in the same language using English letters.
5. Get one answer, **Before you go**: which places to see, which to skip and why, what they confirmed on the call, and what to check yourself. A cost the price leaves out, such as electricity by the meter, a joining fee or parts if needed, is listed beside it. Share it, or bargain again with a new target.
6. Or try her yourself: in the 90-second game you are the owner, and she tries to bring your price down. It is typed and in English for now.

Practice calls are written, so **Listen** has each line spoken when you ask for it, about ₹2 for 1,000 letters. Nothing is spoken, or paid for, until then.

In our runs, two written practice calls cost ₹0.20 to ₹0.40 with everything around them, and a spoken call of just over a minute cost about ₹2. The server stops using Sarvam once it has spent `MAX_RUPEES` (₹20 unless you change it). `FIRST_OFFER` sets the first offer as a percent of what a place asks, for example `45`, or `month=45,service=35` for rent and for someone who comes to do a job.

Searches are kept in `data/searches/` and recordings in `runs/`, on your computer, until you delete the search. What you type, and the voice of anyone who takes a call, goes to Sarvam.

### Call links

A link works once, for one person, and waits 15 minutes. Before joining, the person reads that the caller is an AI and that the call is recorded. Links are served on their own port (8001), where nothing but that one call can be reached.

A browser gives a page the microphone only on `localhost` or over https. So for someone else's phone, port 8001 needs an https address: set it as `SHARE_URL`. Never expose port 8000. It has no password, and answers only to this computer.

### Search places

You can look up real places near you. This is separate from the calls: the app never phones what it finds, and real places are never shown with practice prices. It needs a list on your computer first:

```bash
.venv/bin/pip install duckdb
.venv/bin/python scripts/get_places.py                     # about 15 MB, no account needed
.venv/bin/python -m caller.places "PG room" Ameerpet     # the same search, in the terminal
```

It covers a rectangle around Hyderabad only, and the numbers are not verified. Up to 10 places are shown, sorted by how well they match, rough distance from the middle of the area, and how sure the source is that they exist. Doubtful or old entries are marked "may be out of date". Places that look like pharmacies or hospitals are left out, and searches for medicines are refused.

The list comes from [Overture Maps](https://docs.overturemaps.org/attribution/), with data from Meta, Microsoft, Foursquare and others. Only Indian mobile numbers and Hyderabad landlines are kept. The list stays on your computer in `data/`, which git ignores. Many of the numbers are someone's own mobile, so please do not publish it.

## How it stays honest

These are rules in code, with tests:

- The first sentence says it is an AI and that the call is recorded. Practice calls leave that out, because the other side already knows: it is an AI too, or a person who has just read it on the page above the button that takes the call. Every call the app makes today is one of these. In code, the full opening is what you get unless a call is marked as practice.
- Asked who or what is calling, or whether the call is recorded, it says one fixed sentence: that it is an AI assistant, for whom, and that the call is recorded. It does so if either the model that takes notes or a list of phrases sees the question. A wording that both miss would go unanswered.
- You see and can change everything it will ask and may say about you, before any call.
- The part that makes the calls is never given your upper price limit. What you write about yourself is told without any sentence that has to do with money, and you see what was left out.
- A regular extra charge is added to the price, such as monthly maintenance on a rent. If its amount is not clear, no price is shown as agreed. Electricity by the meter, a one-time fee beside a rent, and costs that come only if needed are not added: they are named as separate, on the call and in the answer, and your upper limit covers only the rent or the job.
- A real person is never told a practice owner's price. Only prices from other real people in the same search are used with them.
- Sentences about prices and other places are fixed, with a blank for the amount. A language model writes only short replies to questions about you, from what you agreed to share.
- Another place's price is used only if that place stated it plainly on one of these calls, has not taken it back, and it covers the same things, such as food.
- An amount is written down only if it was in the words heard. The final price is read back. Without a clear yes that passes a second check, it is shown as "Not promised".
- Requests about medicines and emergencies are declined, because a misheard word could hurt someone. The medicine check in code is a list of words, so it can miss names. For a request, a model checks as well.

Models still decide what a sentence means, so a misheard or misread answer can get through. That is why the recordings are there to check.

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

## Project layout

```text
server.py        Local app server (:8000) and isolated call-link server (:8001)
caller/          Core engine: Sarvam client, call state machine, bargaining, 11 languages, trust checks
app/             Web UI for live searches, dictation, call links, and comparisons
web/             Static interactive replay published on GitHub Pages
eval/            Automated scoring harnesses and tough-owner benchmarks
tests/           Offline unit and property tests (pytest)
deploy/          Dockerfile, Caddyfile, and systemd setup for public hosting
```

## Limits

- No one has taken a call by link in real life yet. It was tested with recorded clips of an owner played into a phone-sized browser, with noise, echo, an interruption and a dropped connection.
- Practice owners are easier to talk to than real people. It has not been tested on a phone line.
- The Hindi and Telugu sentences have not been checked by a native speaker, and translations can be wrong. "Read what it will say" shows them before the calls.
- The app also speaks Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi and Odia. These are new: at least one voice call each with a simulated owner, not checked by native speakers. Tamil, Malayalam, Marathi, Gujarati, Punjabi and Odia agreed the right price on the first try. Kannada took three: the first call ended too early because "I will hang up" was taken as "don't call again", the second broke on a missing line, and the third agreed the right price. In Marathi, "60 days" of warranty was once heard as "7 days", so such numbers are now read back. The Bengali call ended with the price not fixed, because the cost of electricity stayed open.
- 14 varied requests were tried in writing, such as a cake, a tailor, a tent and a gym's opening time. After fixes all 14 reached a result, some with a must-have nobody asked for, which you can remove from the sentence.
- If the person on a call link speaks while the caller is speaking, nothing in it is written down and the caller asks again. Without earphones, on a phone that does not remove echo, that can end the call without a price.
- If you write your upper limit into the request itself, the app looks for it and asks you to take it out. An unusual spelling can get past that.
- The searches cover Hyderabad only.
