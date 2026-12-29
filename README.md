# Call Around

**It phones several places at the same time.** Tell Call Around what you need once. The AI asks your questions, bargains if you want and gives you one answer.

[▶ Play a recorded run of 5 practice calls](https://ouroboros-labs45.github.io/call-around/) · [Watch the 2-minute video](https://ouroboros-labs45.github.io/call-around/demo.mp4)

![Five calls at once. Station Road Transport comes down to ₹5,200 after hearing another place's price](docs/bargain.png)

> "Okay, you can pay 5200 including packing. It won't be any less than that."
> A practice mover who first asked ₹6,400, after hearing that another place had agreed to ₹5,400.

Ask which shop has a charger in stock, get a cake delivered by tomorrow evening or compare movers for a 2BHK. A price from one call can help on another while both are still on the line.

| Language | Example request |
|---|---|
| Hindi | Find a cab for four to Warangal and back on Sunday. Ask about tolls. |
| Telugu | Get a price to replace a laptop screen by Friday. |
| English | Ask three schools about fees for class 1, including books and the bus. |
| Tamil, Kannada, Malayalam | Find a gym with a trainer after 7 pm. |
| Marathi, Bengali, Gujarati | Ask a tailor to stitch a lined blouse by Friday. |
| Punjabi, Odia | Find a function hall for 100 guests and check what’s included. |

- **Practice owners** are played by AI. Their prices are made up.
- **Real places** lets you pick numbers to call. With a [paid phone line](docs/phone.md), the AI introduces itself and says the call is recorded.
- **Follow every line** in English with the original words below. See what each place confirmed and what to check before you order, book or visit.

![The best place and its price, then all five compared](docs/answer.png)

> Phone calling is built in, but we haven’t tried it on a live line because an Indian calling number costs money and needs ID checks. We ran everything else with Sarvam and practice owners played by AI.

## Run it

Use Python 3.11 or newer. The recording works without a key.

```bash
git clone https://github.com/ouroboros-labs45/call-around
cd call-around
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python server.py
```

Open [localhost:8000](http://localhost:8000) and tap **Recorded run**. For your own requests, copy `.env.example` to `.env`, add your [Sarvam key](https://dashboard.sarvam.ai), set `LIVE=1` and restart the server.

## How it works, and where Sarvam is used

| Step | Sarvam product / model | Code |
|---|---|---|
| Dictate your request by voice | Sarvam Dictate `dictate-v1` in Latin letters (`saaras:v4` if it fails) | `caller/dictate.py`, `caller/sarvam.py` |
| Read a quote you already have | Sarvam Document AI (Extract) for files, `sarvam-105b-conversations` for text | `caller/bill.py` |
| Turn your request into questions | `sarvam-105b-conversations` | `caller/brief.py` |
| Turn call speech into text & detect language | `saaras:v4` (`codemix`, auto language switch) | `caller/person.py`, `caller/switch.py` |
| Keep a search, its rounds and its result | none | `caller/search.py` |
| Take notes and translate replies into English | `sarvam-105b-conversations` | `caller/agent.py` |
| Check commitments and answers | `sarvam-prism` | `caller/agent.py`, `caller/trust.py` |
| Play practice owners (separate model) | `gemma4` (Sarvam Token Factory) | `caller/practice.py`, `caller/sarvam.py` |
| Choose a bargaining move | Rules in code | `caller/agent.py`, `caller/board.py` |
| Speak in 11 languages | `bulbul:v4-flash` (streaming TTS) | `caller/person.py`, `caller/sarvam.py` |
| Show one line in English letters on request | Sarvam Transliterate | `server.py`, `caller/sarvam.py` |

## Try a search

1. Type or dictate what you need. It comes back as a short list. Tap any line to change it (on a phone, tap **Edit** first).
2. Review the request, then choose **Call 5 practice owners** or **Real places** to choose numbers.
3. Already have a price? Under **More**, tap **I already have a quote** and type it, or add a photo or one-page PDF of the bill. You check what was read before it is kept. The file goes to Sarvam to be read and the app does not store it. The caller uses it in the bargaining as a quote you already have, and compares it only if it says it covers the same things. It never says who gave it.
4. Watch each place's first and current price live. Tap a place to follow that call, send mid-call nudges, and tap **Listen** to hear it. Tap **Show in English letters** to read one line in the same language using English letters.
5. Get one answer with the best offer, what the owners confirmed and what to check yourself. If an owner gave a clear date and time, download a calendar entry. A cost the price leaves out, such as electricity by the meter, a joining fee or parts if needed, is listed beside it. Share it, or bargain again with a new target.
6. Under **More** on the home page, tap **Play the owner** for a 90-second bargaining game. It uses typed English.

Practice calls use text. **Listen** starts speech synthesis at about ₹2 per 1,000 characters. Preparing requests and running practice calls also use paid models.

In our runs, two written practice calls cost ₹0.20 to ₹0.40 with everything around them, and a spoken call of just over a minute cost about ₹2. On a local server, `MAX_RUPEES` sets the spending limit (₹20 by default). `FIRST_OFFER` sets the first offer as a percent of what a place asks, for example `45`, or `month=45,service=35` for rent and for someone who comes to do a job.

Searches are kept in `data/searches/` and recordings in `runs/`, on your computer, until you delete the search. What you type, and the voice of anyone who takes a call, goes to Sarvam.

### Call links

Pick a language for all the places and change it for any one of them. If the phone line is off, choose **Send a call link instead** in the phone panel. **Send on WhatsApp** opens a draft in that language. You send it yourself. It contains only the link and a short notice about the AI and recording.

A link works once and waits up to 24 hours. Restarting the app ends waiting links. They use no call slot while waiting. The answer updates when a person finishes. Cancel waiting links before bargaining again. Public hosting limits visitors to one link a day and checks the spending limits when the call starts.

The owner sees the request, area, timing and place name. They see the recording notice before joining and hear it again at the start of the call. Local links use port 8001.

A browser gives a page the microphone only on `localhost` or over https. So for someone else's phone, port 8001 needs an https address: set it as `SHARE_URL`. Never expose port 8000. It has no password, and answers only to this computer.

### Search places

On the request screen, choose **Real places**. **Find places** starts with the kind of place and area from your request. Edit either field before searching. Saved places are already in the list. Under **Add your own**, enter a name and number or paste one place per line. **Check on Maps** opens the shop on Google Maps, so you can see that it is still there.

Tick up to four places and choose a language for all. You can change each one. **Call 2 numbers** opens the review with a phone line set up. Only **Call now** dials. Without a line, try practice owners, call the numbers yourself or send a link. Use **Ring yourself** for a landline.

The search covers all of India: about 25 lakh places with a phone number. Download the list once.

```bash
.venv/bin/pip install duckdb
.venv/bin/python scripts/get_places.py                     # about 2 minutes and 800 MB, no account needed
.venv/bin/python -m caller.places "bakery" "Indiranagar, Bengaluru"      # the same search, in the terminal
```

Run it again to get the newest monthly list. The numbers are not verified. Up to 10 places are shown, and it looks further away when there are few nearby. The search uses the kind of place, women’s or men’s hostel names where relevant, and rough distance from the middle of the area. The AI asks about prices and your other needs on the call. Doubtful or old entries are marked "may be out of date". Places that look like pharmacies or hospitals are left out, and searches for medicines are refused.

The list comes from [Overture Maps](https://docs.overturemaps.org/attribution/), with data from Meta, Microsoft, Foursquare and others. Toll-free and call-centre numbers are left out. The list stays in `data/`, which git ignores. Many of the numbers are someone's own mobile, so please do not publish the file. On a public server each network can search 60 times an hour.

## How it stays honest

These are rules in code, with tests:

- Real calls open with the AI and recording notice. Practice owners are simulated and use a shorter opening.
- Asked who or what is calling, or whether the call is recorded, it says one fixed sentence: that it is an AI assistant, for whom, and that the call is recorded. It does so if either the model that takes notes or a list of phrases sees the question. A wording that both miss can go unanswered.
- You see and can change everything it will ask and may say about you, before any call.
- The caller receives a yes or no on whether a price exceeds the private limit. The number stays out of the call brief and WhatsApp draft. What you write about yourself is told without any sentence that has to do with money, and you see what was left out.
- A regular extra charge is added to the price, such as monthly maintenance on a rent. If its amount is not clear, no price is shown as agreed. Electricity by the meter, a one-time fee beside a rent, and costs that come only if needed are not added: they are named as separate, on the call and in the answer, and your upper limit covers only the rent or the job.
- A real person is never told a practice owner's price. Real calls share a separate board for the search round. A place joining later can hear a qualifying price from an earlier call in that round. A quote you supply is identified as yours.
- Sentences about prices and other places are fixed, with a blank for the amount. A language model writes only short replies to questions about you, from what you agreed to share.
- Another place's price is used only if that place stated it plainly on one of these calls, has not taken it back, and it covers the same things, such as food.
- An amount is written down only if it was in the words heard. The final price is read back. Without a clear yes that passes a second check, it is shown as "Price not promised".
- Requests about medicines and emergencies are declined, because a misheard word could hurt someone. The medicine check in code is a list of words, so it can miss names. For a request, a model checks as well.

Models still decide what a sentence means, so a misheard or misread answer can get through. That is why the recordings are there to check.

## Results

Measured on 25 December. The bargaining rules have changed since then.

Each simulated place has a hidden price and hidden answers, so what was written down can be compared with them. On 25 December 2026 we ran 24 text calls for each example, with random places. In each set two places could not help, which leaves 22 calls with prices. Eight earlier calls for each example were used to find and fix mistakes, and are not counted.

| Passed the number check | Room rental | AC repair |
|---|---|---|
| First price | 22 of 22 | 22 of 22 |
| Answers to the questions | 66 of 66 | 44 of 44 |
| Extra charges | 22 of 22 | 21 of 22 |

The first price had to be exactly right. An answer or extra charge passed if it was written down and contained every number in the hidden one, such as an amount, days or a time. The check does not look at wording or at extra numbers, so "included" would pass for "separate".

In those calls it used another place's price 27 times while bargaining. All 27 matched a firm price from that place's own call, for the same things.

These runs test accuracy and honesty, not savings: practice owners are told to come down when they hear a better offer. How much real owners come down is the next thing to measure.

```bash
.venv/bin/python -m pytest                          # no key needed
PYTHONPATH=. .venv/bin/python eval/score.py ac 2 6  # 8 calls, about ₹2
```

## Project layout

```text
server.py        Local app server (:8000) and isolated call-link server (:8001)
caller/          Sarvam client, call state machine, bargaining, 11 languages, trust checks
app/             The screens: request, calls, answer and call links
web/             The recorded page published on GitHub Pages, and the video
eval/            Scoring scripts and practice owners who are hard to deal with
tests/           Tests that need no key (pytest)
deploy/          Dockerfile, Caddyfile, and systemd setup for public hosting
```

## Limits

- Call links were tested with recorded clips of an owner played into a phone-sized browser, with noise, echo, an interruption and a dropped connection.
- Practice owners are easier to talk to than real people.
- The Hindi and Telugu sentences have not been checked by a native speaker, and translations can be wrong. "Read what it will say" shows them before the calls.
- The app also speaks Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi and Odia. These are new: at least one voice call each with a simulated owner, not checked by native speakers. Tamil, Malayalam, Marathi, Gujarati, Punjabi and Odia agreed the right price on the first try. Kannada took three: the first call ended too early because "I will hang up" was taken as "don't call again", the second broke on a missing line, and the third agreed the right price. In Marathi, "60 days" of warranty was once heard as "7 days", so such numbers are now read back. The Bengali call ended with the price not fixed, because the cost of electricity stayed open.
- 14 varied requests were tried in writing, such as a cake, a tailor, a tent and a gym's opening time. After fixes all 14 reached a result, some with a must-have nobody asked for, which you can remove before the calls.
- If the person on a call link speaks while the caller is speaking, nothing in it is written down and the caller asks again. Without earphones, on a phone that does not remove echo, that can end the call without a price.
- If you write your upper limit into the request itself, the app looks for it and asks you to take it out. An unusual spelling can get past that.
- The list of shops covers all of India but is only as good as its sources. Some shops have closed or changed their number. **Check on Maps** first.
