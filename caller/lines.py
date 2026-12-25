"""Everything the caller says about prices, other places or itself is one of these fixed lines.

The language model never writes these, so it cannot invent a rival quote. What it may write
(the name of the thing, and extra questions) is checked here and shown to the user before any call.
"""
import re

from .money import has_spelled_amount, numbers, rupees

VOICES = {"hi-IN": "simran_enhi_customer", "te-IN": "pooja_te_conversation", "en-IN": "simran_en_sales"}
# How a voice speaks, where the usual settings are not the best
STYLE = {"simran_enhi_customer": dict(pace=1.05, temperature=0.7), "ratan_hi_customer_expressive": dict(temperature=0.85, pitch=-0.1)}
LANGUAGES = {"hi-IN": "Hindi", "te-IN": "Telugu", "en-IN": "Indian English"}

PRICE = {
    "hi-IN": {"month": "₹{0} महीना", "day": "₹{0} रोज़", "visit": "एक विज़िट का ₹{0}", "piece": "एक का ₹{0}", "job": "कुल ₹{0}"},
    "te-IN": {"month": "నెలకు ₹{0}", "day": "రోజుకు ₹{0}", "visit": "ఒక విజిట్‌కి ₹{0}", "piece": "ఒక్కోటి ₹{0}", "job": "మొత్తం ₹{0}"},
    "en-IN": {"month": "₹{0} a month", "day": "₹{0} a day", "visit": "₹{0} a visit", "piece": "₹{0} each", "job": "₹{0} in total"},
}
HOW_MUCH = {
    "hi-IN": {"month": "महीने का कितना है?", "day": "एक दिन का कितना लगेगा?", "visit": "एक विज़िट का कितना लगेगा?", "piece": "एक का कितना लगेगा?", "job": "total कितना लेंगे?"},
    "te-IN": {"month": "నెలకి ఎంత అండి?", "day": "రోజుకు ఎంత అవుతుంది అండి?", "visit": "ఒక విజిట్‌కి ఎంత అవుతుంది అండి?", "piece": "ఒక్కోటి ఎంత అండి?", "job": "మొత్తం ఎంత అండి?"},
    "en-IN": {"month": "how much is it a month?", "day": "how much is it a day?", "visit": "how much is one visit?", "piece": "how much is one?", "job": "how much in total?"},
}
# What an extra charge is for, as a question
CHARGE_PER = {
    "hi-IN": {"month": "एक बार का है या हर महीने का", "day": "एक बार का है या हर दिन का", "visit": "एक बार का है या हर विज़िट का", "piece": "एक बार का है या हर एक का", "job": "एक ही बार का है ना"},
    "te-IN": {"month": "ఒకసారేనా, ప్రతి నెలా", "day": "ఒకసారేనా, ప్రతి రోజూ", "visit": "ఒకసారేనా, ప్రతి విజిట్‌కీ", "piece": "ఒకసారేనా, ఒక్కోదానికీ", "job": "ఒకసారే కదా"},
    "en-IN": {"month": "is it one time or every month", "day": "is it one time or every day", "visit": "is it one time or every visit", "piece": "is it one time or for each one", "job": "is it just one time"},
}
WITH = {"hi-IN": "{0} मिलाकर", "te-IN": "{0} కలిపి", "en-IN": "including {0}"}
WITHOUT = {"hi-IN": "{0} छोड़कर", "te-IN": "{0} కాకుండా", "en-IN": "not including {0}"}
AND = {"hi-IN": " और ", "te-IN": ", ", "en-IN": " and "}
CAN_YOU = {
    "hi-IN": {"thing": "आपके यहाँ मिल जाएगा?", "service": "हो जाएगा?"},
    "te-IN": {"thing": "ఇప్పుడు మీ దగ్గర ఉందా అండి?", "service": "చేయగలరా అండి?"},
    "en-IN": {"thing": "Do you have one?", "service": "Can you do that?"},
}

# A list holds different ways to say the same thing. The nth one means the same in every language.
LINES = {
    "hi-IN": {
        "open": "नमस्ते जी, {who} के लिए {in_area}{want} चाहिए। मैं उनकी AI assistant हूँ, call record हो रही है। {can_you}",
        "open_practice": "नमस्ते जी, {who} के लिए {in_area}{want} चाहिए था। {can_you}",
        "hello_again_practice": "नमस्ते जी, {who} के लिए फिर से call कर रही हूँ।",
        "hello_again": "नमस्ते जी, {who} के लिए फिर से call कर रही हूँ। मैं AI assistant हूँ, call record हो रही है।",
        "available": "जी, {in_area}{want} चाहिए। {can_you}",
        "price": ["{how_much}", "और {how_much}"],
        "covers": "{item}, सब इसी में है, या कुछ अलग से?",
        "item": ["{item} इसी में है, या अलग से?", "इसमें {item} भी आ गया ना?"],
        "cost": ["{item} का अलग से कितना?", "और {item} का कितना लेंगे?"],
        "charges": ["और ऊपर से कुछ लगता है?", "बाकी और कोई charge तो नहीं?"],
        "charge_amount": "वो अलग वाला charge ठीक-ठीक कितना है, और {charge_per}?",
        "reason": ["{reason} थोड़ा कम कर दीजिए ना?", "देखिए, {reason} कुछ तो कम कीजिए?"],
        "rival": ["देखिए, एक और जगह से {covers} {price} बोला है। आप उससे कम में कर पाएँगे?", "सच बताऊँ, दूसरी जगह वाले {covers} {price} बोल रहे हैं। आप थोड़ा और कम करेंगे?"],
        "your_total": "{covers} आपका {price} पड़ रहा है।",
        "budget": ["{covers} {price} तक हो जाए तो बात बन जाए। हो पाएगा?", "उनका मन {covers} {price} का था। इतने में कर दीजिए ना?"],
        "best": ["थोड़ा कम हो जाएगा?", "इसमें कुछ कम कीजिए ना?"],
        "waive": "चलिए, rate वही रखिए। पर ऊपर वाला charge हटा दीजिए ना?",
        "ease": "चलिए, rate वही रखिए। {less}",
        "confirm": ["तो {covers} {price}, पक्का ना?", "तो {covers} {price} final मान लूँ?"],
        "confirm_extra": ["तो {covers} {price}, और उसके ऊपर {extra} अलग से, पक्का ना?"],
        "bye": "बढ़िया जी, मैं उन्हें बता देती हूँ। ठीक लगा तो वो ख़ुद call करेंगे। Thank you!",
        "bye_none": "कोई बात नहीं जी, बताने के लिए thank you.",
        "bye_stop": "Sorry जी, आपको परेशान किया। हम दोबारा call नहीं करेंगे।",
        "bye_ai": "कोई बात नहीं जी, मैं उन्हें बता दूँगी कि आप उन्हीं से बात करेंगे। Thank you!",
        "ai_reason": "जी, मैं AI ही हूँ। {reason} बस दो minute लगेंगे। या चाहें तो वो ख़ुद आपको call कर सकते हैं?",
        "again": ["Sorry जी, आवाज़ कटी। एक बार फिर बोलेंगे?", "Sorry, ठीक से सुनाई नहीं दिया। फिर से बताइए?"],
        "am_ai": ["हाँ जी, AI ही हूँ! {who} के लिए पूछ रही हूँ।", "जी हाँ, AI ही हूँ, {who} की तरफ़ से।"],
        "not_person": "नहीं जी, इंसान नहीं, AI हूँ। {who} के लिए पूछ रही हूँ।",
        "recorded": "जी हाँ, ये call record हो रही है।",
        "dont_know": "ये मुझे नहीं पता, ये तो वही बता पाएँगे।",
        "no_address": "Address और number वो ख़ुद call करके दे देंगे।",
        "no_booking": "Booking और payment मैं नहीं कर सकती, वो ख़ुद देखेंगे।",
        "ok": ["अच्छा जी।", "ठीक है।", "हाँ जी।"],
        "high": ["अरे, ये तो थोड़ा ज़्यादा है।", "अच्छा, थोड़ा महँगा नहीं है?"],
        "good": ["चलिए, ये हुई ना बात।", "अरे वाह, बढ़िया जी।"],
        "down": ["अच्छा, thank you जी।", "Thank you जी, कुछ तो कम हुआ।"],
        "held": ["समझ गई जी, thank you।", "अच्छा जी, आपकी बात समझ गई।"],
        "same": ["अच्छा, समझ गई।", "ठीक है जी।"],
    },
    "te-IN": {
        "open": "నమస్తే అండి, {who} కోసం {in_area}{want} కావాలి. నేను వాళ్ళ AI assistant-ని, call record అవుతోంది. {can_you}",
        "open_practice": "నమస్తే అండి, {who} కోసం {in_area}{want} కావాలి. {can_you}",
        "hello_again_practice": "నమస్తే అండి, {who} కోసం మళ్ళీ call చేస్తున్నాను.",
        "hello_again": "నమస్తే అండి, {who} కోసం మళ్ళీ call చేస్తున్నాను. నేను AI assistant-ని, call record అవుతోంది.",
        "available": "అదే అండి, {in_area}{want} కావాలి. {can_you}",
        "price": ["{how_much}", "మరి {how_much}"],
        "covers": "{item}, అన్నీ ఇందులోనేనా, లేక ఏదైనా విడిగానా?",
        "item": ["{item} ఇందులోనేనా, లేక విడిగానా?", "ఇందులో {item} కూడా వచ్చేసినట్టేనా?"],
        "cost": ["{item} విడిగా ఎంత అండి?", "మరి {item} కి ఎంత తీసుకుంటారు?"],
        "charges": ["ఇంకా పైన ఏమైనా ఉంటుందా?", "ఇంకేమీ charges లేవు కదా?"],
        "charge_amount": "ఆ విడి charge సరిగ్గా ఎంత అండి, {charge_per}?",
        "reason": ["{reason} కొంచెం తగ్గించండి అండి?", "చూడండి, {reason} కొంచెమైనా తగ్గించరా?"],
        "rival": ["చూడండి, ఇంకో చోట {covers} {price} చెప్పారు. మీరు అంతకంటే తక్కువకి ఇవ్వగలరా?", "నిజం చెప్పాలంటే, వేరే చోట {covers} {price} అంటున్నారు. మీరు ఇంకొంచెం తగ్గిస్తారా?"],
        "your_total": "{covers} మీది {price} పడుతోంది.",
        "budget": ["{covers} {price} అయితే కుదిరిపోతుంది. అవుతుందా అండి?", "వాళ్ళు {covers} {price} అనుకున్నారు. అంతకి ఇవ్వండి అండి?"],
        "best": ["కొంచెం తగ్గుతుందా అండి?", "ఇందులో కొంచెం తగ్గించండి?"],
        "waive": "సరే, rate అదే ఉంచండి. కానీ ఆ పైన charge తీసేయండి?",
        "ease": "సరే, rate అదే ఉంచండి. {less}",
        "confirm": ["అయితే {covers} {price}, ఖాయమే కదా?", "అయితే {covers} {price} final అనుకోవచ్చా?"],
        "confirm_extra": ["అయితే {covers} {price}, దాని పైన విడిగా {extra}, ఖాయమే కదా?"],
        "bye": "బాగుంది అండి, వాళ్ళకి చెప్తాను. నచ్చితే వాళ్ళే call చేస్తారు. Thank you!",
        "bye_none": "పర్వాలేదు అండి, చెప్పినందుకు thank you.",
        "bye_stop": "Sorry అండి, ఇబ్బంది పెట్టాను. మళ్ళీ call చేయము.",
        "bye_ai": "పర్వాలేదు అండి, మీరు వాళ్ళతోనే మాట్లాడతారని చెప్తాను. Thank you!",
        "ai_reason": "అవునండి, నేను AI-నే. {reason} రెండు నిమిషాలే పడుతుంది. లేదా వాళ్ళే మీకు call చేయవచ్చా?",
        "again": ["Sorry అండి, సరిగ్గా వినపడలేదు. ఇంకోసారి చెప్తారా?", "Sorry, voice కట్ అయింది. మళ్ళీ చెప్పండి?"],
        "am_ai": ["అవునండి, AI-నే! {who} కోసం అడుగుతున్నాను.", "అవునండి, నేను AI-నే, {who} తరఫున."],
        "not_person": "కాదండి, మనిషిని కాదు, AI-ని. {who} కోసం అడుగుతున్నాను.",
        "recorded": "అవునండి, ఈ call record అవుతోంది.",
        "dont_know": "అది నాకు తెలియదు అండి, వాళ్ళే చెప్పగలరు.",
        "no_address": "Address, number వాళ్ళే call చేసి ఇస్తారు అండి.",
        "no_booking": "Booking, payment నేను చేయలేను అండి, వాళ్ళే చూసుకుంటారు.",
        "ok": ["సరే అండి.", "ఓకే.", "అలాగా అండి."],
        "high": ["అయ్యో, కొంచెం ఎక్కువే అండి.", "అలాగా, కొంచెం ఎక్కువ కదా?"],
        "good": ["ఆ, ఇది బాగుంది.", "అబ్బా, చాలా బాగుంది అండి."],
        "down": ["సరే, thank you అండి.", "Thank you అండి, కొంచెం తగ్గింది."],
        "held": ["అర్థమైంది అండి, thank you.", "సరే అండి, మీ మాట అర్థమైంది."],
        "same": ["సరే, అర్థమైంది.", "సరే అండి."],
    },
    "en-IN": {
        "open": "Hi, I'm looking for {want}{in_area}, for {who}. I'm their AI assistant, and this call is recorded. {can_you}",
        "open_practice": "Hi, I'm looking for {want}{in_area}, for {who}. {can_you}",
        "hello_again_practice": "Hi, I'm calling again for {who}.",
        "hello_again": "Hi, I'm calling again for {who}. I'm the AI assistant, and this call is recorded.",
        "available": "So, it's {want}{in_area}. {can_you}",
        "price": ["{how_much}", "And {how_much}"],
        "covers": "Is {item} all in that, or is some of it extra?",
        "item": ["Is {item} in that, or extra?", "And that includes {item}, right?"],
        "cost": ["How much more is {item}?", "And how much do you take for {item}?"],
        "charges": ["Anything else on top of that?", "No other charges, right?"],
        "charge_amount": "That extra charge, how much is it exactly, and {charge_per}?",
        "reason": ["{reason} Could you bring it down a bit?", "See, {reason} Can you do something on the price?"],
        "rival": ["See, another place told us {price}, {covers}. Can you do better than that?", "To be honest, another place is saying {price}, {covers}. Will you come down a little more?"],
        "your_total": "Yours is coming to {price}, {covers}.",
        "budget": ["If it's {price}, {covers}, it works. Can you do that?", "They had {price} in mind, {covers}. Can you do it for that?"],
        "best": ["Can you bring that down a little?", "Something less on that, please?"],
        "waive": "Fine, keep the rate. But will you drop that extra charge?",
        "ease": "Fine, keep the rate. {less}",
        "confirm": ["So that's {price}, {covers}. Fixed?", "So that's {price}, {covers}. Shall I take that as final?"],
        "confirm_extra": ["So that's {price}, {covers}, and {extra} extra on top. Fixed?"],
        "bye": "Great, I'll tell them. If they like it, they'll call you themselves. Thank you!",
        "bye_none": "No problem, thanks for telling me.",
        "bye_stop": "Sorry to have troubled you. We won't call again.",
        "bye_ai": "No problem. I'll tell them you'd rather speak to them directly. Thank you!",
        "ai_reason": "Yes, I'm an AI. {reason} It'll only take two minutes. Or would you like them to call you themselves?",
        "again": ["Sorry, your voice cut out. Could you say that again?", "Sorry, I didn't catch that. Once more?"],
        "am_ai": ["Yes, I'm an AI! I'm asking for {who}.", "Yes, I'm an AI all right, calling for {who}."],
        "not_person": "No, not a person, I'm an AI. I'm asking for {who}.",
        "recorded": "Yes, this call is being recorded.",
        "dont_know": "I don't know that one, they'd have to tell you.",
        "no_address": "They'll give you the address and number themselves when they call.",
        "no_booking": "I can't do the booking or payment, they'll handle that themselves.",
        "ok": ["Okay.", "Alright.", "Got it."],
        "high": ["Oh, that's a bit high.", "Hmm, isn't that a little expensive?"],
        "good": ["Now we're talking.", "Oh, that's great."],
        "down": ["Okay, thank you.", "Thank you, that's a little better."],
        "held": ["I understand, thank you.", "Okay, I hear you."],
        "same": ["Okay, I see.", "Alright."],
    },
}
# "Who is this?", "are you a robot?", "is this a real person?": answered by a fixed line, whatever the model made of it.
ASKS_WHO = re.compile(r"\bwho(?:'s| is| am i| are)? (?:this|that|you|calling|speaking|talking)\b|\bwho(?:'s| is) (?:on the (?:line|phone)|there)\b|\byour name\b|"
                      r"\b(?:are|r) (?:you|u) (?:even |really |actually )?(?:an? |some |the )?(?:real\b|human|person|robot|bot\b|machine|ai\b|computer|recording|chatbot)|\b(?:is (?:this|it)|this is|am i (?:talking|speaking) (?:to|with)) (?:an? |some |the )?(?:real (?:person|human|man|woman)|human|person|robot|bot\b|machine|ai\b|computer|recorded|recording)|\byou(?:'re| are) (?:an? )?(?:robot|bot\b|machine|ai\b|computer)|"
                      r"\b(?:kaun|kon) (?:bol|baat|hai|ho|hain)|\baap kaun|\b(?:aap|tum|ye|yeh) (?:ek )?(?:robot|machine|ai|insaan|computer)\b|"
                      r"कौन (?:बोल|बात|हैं|है|हो)|(?:आप|तुम) कौन|आपका नाम|(?:आप|तुम|ये|यह) (?:कोई |एक |सच में |असली )*(?:रोबोट|रोबो|मशीन|इंसान|इन्सान|आदमी|AI|एआई|ए आई|robot|machine|bot|computer|कंप्यूटर)|(?:असली|सच में) (?:इंसान|इन्सान|आदमी)|रोबोट|"
                      r"ఎవరు (?:మాట్లాడ|అండి|మీరు|call|కాల్|ఫోన్)|ఎవరండి|మీరు ఎవరు|మీ పేరు|మీరు (?:ఒక |నిజంగా |అసలు )*(?:రోబో|మెషిన్|మనిషే|మనిషి|AI|ఏఐ|robot|machine|bot|computer|కంప్యూటర్)|నిజమైన మనిషి|రోబో", re.I)
ASKS_RECORDED = re.compile(r"\b(?:are you|is (?:this|it|the call)|being|you) (?:call )?(?:being )?record(?:ed|ing)\b|(?:record|रिकॉर्ड|रिकार्ड|రికార్డ్)\S* (?:हो रह|कर रह|है क्या|చేస్తున్న|అవుతో)|\brecord (?:ho|kar) rah", re.I)
SOMEONE = {"hi-IN": "एक जन", "te-IN": "ఒకరి", "en-IN": "someone"}

# Words that would turn free-written text into a claim about another place, or a promise.
CLAIMS = re.compile(r"\banother\b|\bother (?:pg|place|shop|quote|offer|people)s?\b|\belsewhere\b|\bcheaper\b|\btold (?:us|me)\b|\bcompetitor|"
                    r"दूसर|किसी और|और जगह|बाकी PG|सस्ता|ఇంకో|వేరే|మరో|చౌక", re.I)
PROMISES = re.compile(r"\bbook(?:ing|ed)?\b|\badvance\b|\bconfirm|\bpromise|\breserve|\bguarantee we\b|\b(?:will|can|'ll) pay\b|"
                      r"बुक|पक्का|एडवांस|రిజర్వ్|బుక్|ఖాయం|అడ్వాన్స్", re.I)
# Free-written text that touches this is never spoken; the fixed "I'm an AI" line is.
IDENTITY = re.compile(r"\b(?:real|actual) (?:person|human)\b|\b(?:i am|i'm|this is) (?:a |an |not )|\bhuman\b|\brobot\b|\bnot (?:a|an) (?:ai|bot|machine)\b|\bai\b|"
                      r"इंसान|आदमी हूँ|मशीन नहीं|रोबोट|మనిషిని|మెషిన్ కాదు|రోబో", re.I)


def unsafe(text: str, allowed: set[int], question: bool = False) -> str | None:
    """Why this free-written text may not be spoken, or None if it may."""
    text = text.strip()
    if not text:
        return "It was empty."
    if len(text) > 200 or "\n" in text or "{" in text:
        return "It was too long."
    if CLAIMS.search(text):
        return "It never says anything about another place except a real price it heard."
    if PROMISES.search(text):
        return "It never books, pays or promises."
    if IDENTITY.search(text):
        return "Only the fixed line may say what it is."
    if not numbers(text) <= allowed or has_spelled_amount(text):
        return "It had a number you did not give."
    if question and not text.endswith("?"):
        return "It was not a question."
    return None


def together(lang: str, names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + AND[lang] + names[-1] if names else ""


def price_text(lang: str, amount: int, per: str) -> str:
    return PRICE[lang][per].format(rupees(amount))


def covers_text(lang: str, inside: list[str], outside: list[str]) -> str:
    """'including food', 'not including food', or both."""
    parts = [WITH[lang].format(together(lang, inside))] if inside else []
    parts += [WITHOUT[lang].format(together(lang, outside))] if outside else []
    return ", ".join(parts)


def in_area(lang: str, area: str, needed: bool = True) -> str:
    """Not said when the thing itself names the place: "a house shift from Gachibowli to Uppal"."""
    return {"hi-IN": f"{area} में ", "te-IN": f"{area}లో ", "en-IN": f" in {area}"}[lang] if needed else ""


def line(lang: str, name: str, pick: int = 0, **blanks) -> str:
    """Fill a fixed line. An empty blank takes its comma with it."""
    text = LINES[lang][name]
    if isinstance(text, list):
        text = text[pick % len(text)]
    text = text.format_map({"price": "", "covers": "", "reason": "", **blanks} | ({"in_area": in_area(lang, blanks["area"])} if "area" in blanks and "in_area" not in blanks else {}))
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(?:,\s*)+(?=[.।,])", "", text)
    text = re.sub(r"^[\s,]+", "", text).replace(" ,", ",").strip()
    return re.sub(r"(^|[.!?] )([a-z])", lambda m: m[1] + m[2].upper(), text) if lang == "en-IN" else text
