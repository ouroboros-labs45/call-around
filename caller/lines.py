"""Everything the caller says about prices, other PGs or itself is one of these fixed lines.

The language model never writes these, so it cannot invent a rival quote.
"""
from .money import rupees

VOICES = {"hi-IN": "simran_hi_recovery", "te-IN": "pooja_te_conversation", "en-IN": "simran_en_sales"}
LANGUAGES = {"hi-IN": "Hindi", "te-IN": "Telugu", "en-IN": "Indian English"}

WITH_FOOD = {
    "hi-IN": {True: "खाने के साथ", False: "बिना खाने के"},
    "te-IN": {True: "భోజనంతో కలిపి", False: "భోజనం లేకుండా"},
    "en-IN": {True: "with food", False: "without food"},
}

LINES = {
    "hi-IN": {
        "open": "नमस्ते! मैं एक AI असिस्टेंट हूँ। {area} में PG ढूँढ रहे एक व्यक्ति की तरफ़ से कॉल कर रही हूँ, और यह कॉल रिकॉर्ड हो रही है। क्या आपके यहाँ कोई कमरा खाली है?",
        "vacancy": "क्या अभी कोई कमरा या बेड खाली है?",
        "rent": "महीने का किराया कितना है?",
        "food": "क्या किराए में खाना शामिल है, या अलग से है?",
        "food_cost": "खाने का महीने का अलग से कितना लगेगा?",
        "deposit": "डिपॉज़िट कितना देना होगा?",
        "electricity": "बिजली का बिल किराए में शामिल है, या अलग?",
        "charges": "इसके अलावा हर महीने कोई और चार्ज है, जैसे AC, पानी या मेंटेनेंस?",
        "curfew": "रात को आने का कोई समय तय है?",
        "rival": "आज एक दूसरे PG ने हमें {food} ₹{amount} महीना बताया है। क्या आप उससे कम कर सकते हैं?",
        "your_total": "खाना मिलाकर आपका कुल ₹{amount} महीना होता है।",
        "budget": "उनका बजट {food} ₹{amount} महीना है। क्या इतने में हो सकता है?",
        "best": "क्या इसमें कुछ कम हो सकता है?",
        "confirm": "तो {food} ₹{amount} महीना, यह पक्का है ना?",
        "bye": "बहुत धन्यवाद। मैं उन्हें यह सब बता दूँगी। कमरा देखना होगा तो वे ख़ुद आपसे बात करेंगे।",
        "bye_none": "कोई बात नहीं, बताने के लिए धन्यवाद।",
        "bye_stop": "माफ़ कीजिए, आपको परेशान किया। हम दोबारा कॉल नहीं करेंगे।",
        "again": "माफ़ कीजिए, ठीक से सुनाई नहीं दिया। एक बार फिर बताएँगे?",
        "am_ai": "जी, मैं AI असिस्टेंट हूँ, इंसान नहीं।",
        "dont_know": "यह मुझे नहीं पता, मैं उनसे पूछकर बताने को कहूँगी।",
        "no_booking": "मैं बुकिंग या पेमेंट नहीं कर सकती, वह वे ख़ुद तय करेंगे।",
    },
    "te-IN": {
        "open": "నమస్కారం అండి! నేను ఒక AI అసిస్టెంట్‌ని. {area}లో PG వెతుకుతున్న ఒకరి తరఫున కాల్ చేస్తున్నాను, ఈ కాల్ రికార్డ్ అవుతోంది. మీ దగ్గర రూమ్ ఖాళీగా ఉందా?",
        "vacancy": "ఇప్పుడు రూమ్ గానీ బెడ్ గానీ ఖాళీగా ఉందా అండి?",
        "rent": "నెలకు అద్దె ఎంత అండి?",
        "food": "అద్దెలో భోజనం కలిపి ఉందా, లేక విడిగానా?",
        "food_cost": "భోజనానికి నెలకు విడిగా ఎంత అవుతుంది?",
        "deposit": "డిపాజిట్ ఎంత ఇవ్వాలి?",
        "electricity": "కరెంట్ బిల్లు అద్దెలో కలిపి ఉందా, లేక విడిగానా?",
        "charges": "ఇవి కాకుండా నెలకు ఇంకేమైనా ఛార్జీలు ఉన్నాయా, AC, నీళ్ళు, మెయింటెనెన్స్ లాంటివి?",
        "curfew": "రాత్రి లోపలికి రావడానికి ఏదైనా టైమ్ ఉందా?",
        "rival": "ఈరోజు ఇంకో PG వాళ్ళు మాకు {food} నెలకు ₹{amount} చెప్పారు. మీరు అంతకంటే తగ్గించగలరా?",
        "your_total": "భోజనంతో కలిపి మీది మొత్తం నెలకు ₹{amount} అవుతుంది.",
        "budget": "వాళ్ళ బడ్జెట్ {food} నెలకు ₹{amount}. అంతకి ఇవ్వగలరా అండి?",
        "best": "ఇందులో ఏమైనా తగ్గించగలరా అండి?",
        "confirm": "అంటే {food} నెలకు ₹{amount}, ఇది ఖాయమే కదా అండి?",
        "bye": "చాలా థ్యాంక్స్ అండి. ఇవన్నీ వాళ్ళకి చెప్తాను. రూమ్ చూడాలనుకుంటే వాళ్ళే మీతో మాట్లాడతారు.",
        "bye_none": "పర్వాలేదు అండి, చెప్పినందుకు థ్యాంక్స్.",
        "bye_stop": "ఇబ్బంది పెట్టినందుకు క్షమించండి. మళ్ళీ కాల్ చేయము.",
        "again": "క్షమించండి, సరిగ్గా వినిపించలేదు. ఇంకోసారి చెప్తారా?",
        "am_ai": "అవునండి, నేను AI అసిస్టెంట్‌ని, మనిషిని కాదు.",
        "dont_know": "అది నాకు తెలియదు అండి, వాళ్ళని అడిగి చెప్పమంటాను.",
        "no_booking": "నేను బుకింగ్ గానీ పేమెంట్ గానీ చేయలేను, అది వాళ్ళే నిర్ణయిస్తారు.",
    },
    "en-IN": {
        "open": "Hello! I'm an AI assistant, calling for someone who is looking for a PG in {area}. This call is being recorded. Do you have a room free?",
        "vacancy": "Is there a room or a bed free right now?",
        "rent": "How much is the rent per month?",
        "food": "Is food included in that, or extra?",
        "food_cost": "How much extra is food per month?",
        "deposit": "How much is the deposit?",
        "electricity": "Is electricity included, or separate?",
        "charges": "Any other monthly charges, like AC, water or maintenance?",
        "curfew": "Is there a time they have to be back by at night?",
        "rival": "Another PG told us ₹{amount} a month {food} today. Can you go lower than that?",
        "your_total": "With food, yours comes to ₹{amount} a month in total.",
        "budget": "Their budget is ₹{amount} a month {food}. Could you do it for that?",
        "best": "Can you bring that down a little?",
        "confirm": "So that's ₹{amount} a month {food}. Is that fixed?",
        "bye": "Thank you so much. I'll pass this on. If they'd like to see the room, they'll contact you themselves.",
        "bye_none": "No problem, thank you for telling me.",
        "bye_stop": "Sorry to have troubled you. We won't call again.",
        "again": "Sorry, I didn't catch that. Could you say it again?",
        "am_ai": "Yes, I'm an AI assistant, not a person.",
        "dont_know": "I don't know that one. I'll ask them to tell you.",
        "no_booking": "I can't book or pay for anything. They'll decide that themselves.",
    },
}

# Words that would turn a free-written answer into a claim about another PG or a promise.
OFF_LIMITS = [
    "दूसर", "और PG", "बाकी PG", "కొత్త PG", "ఇంకో", "వేరే", "మరో", "another", "other pg", "elsewhere",
    "बुक", "पक्का", "एडवांस", "బుక్", "ఖాయం", "అడ్వాన్స్", "book", "advance", "confirm", "promise",
]


# A free-written answer that touches this is replaced by the fixed "I'm an AI" line.
IDENTITY = ["person", "human", "robot", "machine", " ai ", "इंसान", "आदमी", "मशीन", "रोबोट", "మనిషి", "మెషిన్", "రోబో"]


def line(lang: str, name: str, amount: int | None = None, with_food: bool | None = None, area: str = "") -> str:
    return LINES[lang][name].format(
        amount=rupees(amount) if amount is not None else "",
        food=WITH_FOOD[lang][with_food] if with_food is not None else "",
        area=area,
    ).replace("  ", " ")
