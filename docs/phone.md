# Calling an Indian mobile

It phones several places at the same time. The phone line is off by default. Calling is built in, but we haven’t tried a live line because an Indian calling number costs money and needs ID checks. The tests use a local fake for both the carrier and Sarvam.

## Check eligibility first

Ask Vobiz whether your account can make these AI calls to Indian mobiles. Its [KYC guide](https://www.vobiz.ai/docs/compliance/india/kyc) offers **Individual** verification with Aadhaar and PAN. Its [India calling rules](https://www.vobiz.ai/docs/compliance/india/calling-regulations) say “Only businesses registered in India” can rent Indian numbers and make domestic calls. They also prohibit cold calls and require explicit digital consent for commercial calls. Personal eligibility is unclear. Leave calls off unless Vobiz confirms your use, number type and consent requirements. A saved number alone gives no permission.

## Set up the line

1. Use the [Vobiz console](https://console.vobiz.ai/app/register). Complete KYC for your approved account type. In **DID**, choose an Indian number approved for your calls. Check the setup and monthly fees before pressing **Buy**. Allow a couple of minutes for registration. [Buying a number](https://www.vobiz.ai/docs/buy-a-phone-number)
2. Copy your Auth ID and Auth Token from the dashboard. Check **Settings → Limits & Quotas** for concurrent calls and calls per second. The app starts calls 0.4 seconds apart. Use one slot if your account allows fewer than three starts per second. [Credentials](https://www.vobiz.ai/docs/api-reference/authentication) · [Limits](https://www.vobiz.ai/docs/faq/purchase-concurrency-cps)
3. Keep the app on localhost port 8000. Give port 8001 a public HTTPS address with WebSocket support in India. Forward only `/phone/` to that port. Keep the private callback URLs out of logs. Set `PHONE_URL` to the origin, for example `https://calls.example.org`. Vobiz requires domestic media to stay in India. Check your hosting and speech processing arrangements. [Domestic calling](https://www.vobiz.ai/docs/faq/domestic-calling-india)
4. Copy the phone entries from `.env.example` into the project's `.env`. Set `VOBIZ_AUTH_ID`, `VOBIZ_AUTH_TOKEN`, and `VOBIZ_FROM` (the purchased caller ID with +91). Set `PHONE_SLOTS` to your approved concurrent count, up to four. Start with one. Leave `PUBLIC_HOST` and `PUBLIC` empty. Keep your existing `SARVAM_API_KEY` and `LIVE=1`.
5. Set `PHONE_COST` to the highest Vobiz charge for one ten-minute call, rounded up to whole rupees. Include any connection, ringing, streaming, rounding and tax charges. Check the account tariff first. The [pricing page](https://www.vobiz.ai/pricing) opens on US rates. We could not verify a single India price or default channel count for this use.
6. Set `REAL_CALLS=1` last and restart the local server. Remove it to turn phone calls off.

## What a search costs

The app reserves `PHONE_COST` plus ₹10 for Sarvam per attempt. If the full carrier charge is ₹8, the confirmation shows up to ₹18 for one call or ₹72 for four. This is an example. The ceiling depends on the tariff you enter and the app's speech cost estimates. The provider bill can differ if rates or fees change. Number rental and work already done to prepare the request are separate.

[Sarvam pricing](https://docs.sarvam.ai/api/pricing) lists ₹0.49 per minute for speech recognition, ₹2 per 1,000 characters for Bulbul v4 Flash, and separate model charges. The app also checks your existing `MAX_RUPEES` limit. A low balance can end a call early.

The defaults allow four attempts and ₹80 in reservations per India day. Change `PHONE_DAILY` and `PHONE_RUPEES` to lower them. Busy and unanswered calls count. Keep `data/phone.sqlite3` even when deleting searches. It holds the daily attempts and permanent stop list.

## Try your own phone first

Between 10 am and 7 pm India time, prepare a request. Choose **Real places**. Enter your name and Indian mobile under **Add your own** and tap **Add place**. You can also paste one name and number per line or use **Find places** anywhere in India. Check each number and get permission before calling.

Tick up to your phone slot limit. Pick one language for all and change any place’s language as needed. For landlines, use **Ring yourself**. Tap **Call 1 number** to review the call. Phone calls run together in their own search. Check the names, numbers and maximum cost on the final screen. Only **Call now** starts dialing.

Answer and listen for the AI and recording notice first. Try interrupting. Say “don't call again” and check that the assistant thanks you and ends the call. This permanently blocks that number in the app. Check the recording and charge before using the line again. Speech recognition and voicemail detection can miss things.

## Why this route

Sarvam's [renting guide](https://docs.sarvam.ai/voice-agents/deploy/telephony/rent-from-sarvam) offers individual KYC and numbers through Vobiz. [Instant outbound](https://docs.sarvam.ai/conversations/api/instant-outbound/create) takes an agent ID and version. [Deploy with code](https://docs.sarvam.ai/voice-agents/deploy/deploy-with-code) describes voice sessions. The [Voice Agents index](https://docs.sarvam.ai/voice-agents/llms.txt) gives no way to take over every line on an outbound phone call. The [models page](https://docs.sarvam.ai/voice-agents/build/models) rules out a custom LLM. The [harness](https://docs.sarvam.ai/voice-agents/build/concepts/harness) says “The LLM reasons, and either responds or calls a tool.” A tool cannot enforce the bargaining rules on every turn.

Vobiz documents the [outbound request](https://www.vobiz.ai/docs/call/make-call), [machine detection](https://www.vobiz.ai/docs/call/machine-detection), [hangup](https://www.vobiz.ai/docs/call/hangup-call) and [two-way audio](https://www.vobiz.ai/docs/xml/stream/stream-events). [Sarvam's Vobiz guide](https://docs.sarvam.ai/api/integration/build-voice-agent-with-vobiz) shows the same 16 kHz Linear16 format as the app. The assistant can decide every line and use the real offers from this search. The [hangup codes](https://www.vobiz.ai/docs/concepts/hangup-causes) identify busy, no answer and voicemail when supplied. The outbound callback field list omits the cause code, so some calls may show only that they ended before pickup.
