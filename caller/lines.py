"""Everything the caller says about prices, other places or itself is one of these fixed lines.

The language model never writes these, so it cannot invent a rival quote. What it may write
(the name of the thing, and extra questions) is checked here and shown to the user before any call.
"""
import re

from .money import has_spelled_amount, numbers, rupees

VOICES = {"hi-IN": "simran_hi_recovery", "te-IN": "pooja_te_conversation", "en-IN": "simran_en_sales"}
LANGUAGES = {"hi-IN": "Hindi", "te-IN": "Telugu", "en-IN": "Indian English"}

PRICE = {
    "hi-IN": {"month": "₹{0} महीना", "day": "₹{0} रोज़", "visit": "एक विज़िट का ₹{0}", "piece": "एक का ₹{0}", "job": "कुल ₹{0}"},
    "te-IN": {"month": "నెలకు ₹{0}", "day": "రోజుకు ₹{0}", "visit": "ఒక విజిట్‌కి ₹{0}", "piece": "ఒక్కోటి ₹{0}", "job": "మొత్తం ₹{0}"},
    "en-IN": {"month": "₹{0} a month", "day": "₹{0} a day", "visit": "₹{0} a visit", "piece": "₹{0} each", "job": "₹{0} in total"},
}
HOW_MUCH = {
    "hi-IN": {"month": "महीने का कितना लगेगा?", "day": "एक दिन का कितना लगेगा?", "visit": "एक विज़िट का कितना लगेगा?", "piece": "एक का कितना लगेगा?", "job": "कुल कितना लगेगा?"},
    "te-IN": {"month": "నెలకు ఎంత అవుతుంది అండి?", "day": "రోజుకు ఎంత అవుతుంది అండి?", "visit": "ఒక విజిట్‌కి ఎంత అవుతుంది అండి?", "piece": "ఒక్కోటి ఎంత అండి?", "job": "మొత్తం ఎంత అవుతుంది అండి?"},
    "en-IN": {"month": "How much is it per month?", "day": "How much is it per day?", "visit": "How much is one visit?", "piece": "How much is one?", "job": "How much will it cost in total?"},
}
WITH = {"hi-IN": "{0} मिलाकर", "te-IN": "{0} కలిపి", "en-IN": "including {0}"}
WITHOUT = {"hi-IN": "{0} छोड़कर", "te-IN": "{0} కాకుండా", "en-IN": "not including {0}"}
AND = {"hi-IN": " और ", "te-IN": ", ", "en-IN": " and "}
CAN_YOU = {
    "hi-IN": {"thing": "क्या अभी आपके यहाँ है?", "service": "क्या आप यह कर सकते हैं?"},
    "te-IN": {"thing": "ఇప్పుడు మీ దగ్గర ఉందా అండి?", "service": "మీరు చేయగలరా అండి?"},
    "en-IN": {"thing": "Do you have that right now?", "service": "Can you do that?"},
}

LINES = {
    "hi-IN": {
        "open": "नमस्ते! मैं एक AI असिस्टेंट हूँ, और यह कॉल रिकॉर्ड हो रही है। {area} में एक व्यक्ति को {want} चाहिए। {can_you}",
        "available": "यानी, {want}। {can_you}",
        "price": "{how_much}",
        "covers": "क्या इसमें {item} शामिल है, या कुछ अलग से है?",
        "item": "क्या इसमें {item} शामिल है, या अलग से है?",
        "cost": "{item} अलग से कितने का होगा?",
        "charges": "इसके अलावा कोई और चार्ज तो नहीं है?",
        "rival": "आज एक दूसरी जगह ने हमें {price} बताया है, {covers}। क्या आप उससे कम कर सकते हैं?",
        "your_total": "{covers} आपका {price} होता है।",
        "budget": "उनका बजट {price} है, {covers}। क्या इतने में हो सकता है?",
        "best": "क्या इसमें कुछ कम हो सकता है?",
        "confirm": "तो {price}, {covers}, यह पक्का है ना?",
        "bye": "बहुत धन्यवाद। मैं उन्हें यह सब बता दूँगी। आगे बात करनी होगी तो वे ख़ुद आपसे संपर्क करेंगे।",
        "bye_none": "कोई बात नहीं, बताने के लिए धन्यवाद।",
        "bye_stop": "माफ़ कीजिए, आपको परेशान किया। हम दोबारा कॉल नहीं करेंगे।",
        "again": "माफ़ कीजिए, ठीक से सुनाई नहीं दिया। एक बार फिर बताएँगे?",
        "am_ai": "जी, मैं AI असिस्टेंट हूँ, इंसान नहीं।",
        "dont_know": "यह मुझे नहीं पता, मैं उनसे पूछकर बताने को कहूँगी।",
        "no_booking": "मैं बुकिंग या पेमेंट नहीं कर सकती, वह वे ख़ुद तय करेंगे।",
    },
    "te-IN": {
        "open": "నమస్కారం అండి! నేను ఒక AI అసిస్టెంట్‌ని, ఈ కాల్ రికార్డ్ అవుతోంది. {area}లో ఒకరికి {want} కావాలి. {can_you}",
        "available": "అంటే, {want}. {can_you}",
        "price": "{how_much}",
        "covers": "ఇందులో {item} కలిపి ఉన్నాయా, లేక ఏదైనా విడిగానా?",
        "item": "ఇందులో {item} కలిపి ఉందా, లేక విడిగానా?",
        "cost": "{item} విడిగా ఎంత అవుతుంది?",
        "charges": "ఇవి కాకుండా ఇంకేమైనా ఛార్జీలు ఉన్నాయా?",
        "rival": "ఈరోజు ఇంకో చోట మాకు {covers} {price} చెప్పారు. మీరు అంతకంటే తగ్గించగలరా?",
        "your_total": "{covers} మీది {price} అవుతుంది.",
        "budget": "వాళ్ళ బడ్జెట్ {covers} {price}. అంతకి చేయగలరా అండి?",
        "best": "ఇందులో ఏమైనా తగ్గించగలరా అండి?",
        "confirm": "అంటే {covers} {price}, ఇది ఖాయమే కదా అండి?",
        "bye": "చాలా థ్యాంక్స్ అండి. ఇవన్నీ వాళ్ళకి చెప్తాను. కావాలంటే వాళ్ళే మీతో మాట్లాడతారు.",
        "bye_none": "పర్వాలేదు అండి, చెప్పినందుకు థ్యాంక్స్.",
        "bye_stop": "ఇబ్బంది పెట్టినందుకు క్షమించండి. మళ్ళీ కాల్ చేయము.",
        "again": "క్షమించండి, సరిగ్గా వినిపించలేదు. ఇంకోసారి చెప్తారా?",
        "am_ai": "అవునండి, నేను AI అసిస్టెంట్‌ని, మనిషిని కాదు.",
        "dont_know": "అది నాకు తెలియదు అండి, వాళ్ళని అడిగి చెప్పమంటాను.",
        "no_booking": "నేను బుకింగ్ గానీ పేమెంట్ గానీ చేయలేను, అది వాళ్ళే నిర్ణయిస్తారు.",
    },
    "en-IN": {
        "open": "Hello! I'm an AI assistant, and this call is being recorded. I'm calling for someone who needs {want} in {area}. {can_you}",
        "available": "Just to check: {want}. {can_you}",
        "price": "{how_much}",
        "covers": "Does that include {item}, or is any of it extra?",
        "item": "Is {item} included in that, or extra?",
        "cost": "How much extra is {item}?",
        "charges": "Are there any other charges on top of that?",
        "rival": "Another place told us {price} today, {covers}. Can you go lower than that?",
        "your_total": "Yours comes to {price}, {covers}.",
        "budget": "Their budget is {price}, {covers}. Could you do it for that?",
        "best": "Can you bring that down a little?",
        "confirm": "So that's {price}, {covers}. Is that fixed?",
        "bye": "Thank you so much. I'll pass this on. If they want to go ahead, they'll contact you themselves.",
        "bye_none": "No problem, thank you for telling me.",
        "bye_stop": "Sorry to have troubled you. We won't call again.",
        "again": "Sorry, I didn't catch that. Could you say it again?",
        "am_ai": "Yes, I'm an AI assistant, not a person.",
        "dont_know": "I don't know that one. I'll ask them to tell you.",
        "no_booking": "I can't book or pay for anything. They'll decide that themselves.",
    },
}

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


def line(lang: str, name: str, **blanks) -> str:
    """Fill a fixed line. An empty blank takes its comma with it."""
    text = LINES[lang][name].format_map({"price": "", "covers": "", **blanks})
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(?:,\s*)+(?=[.।,])", "", text)
    return re.sub(r"^[\s,]+", "", text).replace(" ,", ",").strip()
