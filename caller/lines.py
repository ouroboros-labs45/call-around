"""Everything the caller says about prices, other places or itself is one of these fixed lines.

The language model never writes these, so it cannot invent a rival quote. What it may write
(the name of the thing, and extra questions) is checked here and shown to the user before any call.
"""
import re

from .money import has_spelled_amount, numbers, rupees
from .tongues import CAPTIONS, NAMES, TONGUES, UNITS, UNITS_ONE
from .tongues import VOICES as MORE_VOICES

VOICES = {"hi-IN": "ritu_hi_conversation", "te-IN": "pooja_te_conversation", "en-IN": "simran_en_sales"}
# How a voice speaks, where the usual settings are not the best
STYLE = {"simran_enhi_customer": dict(pace=1.05, temperature=0.7), "ratan_hi_customer_expressive": dict(temperature=0.85, pitch=-0.1)}
LANGUAGES = {"hi-IN": "Hindi", "te-IN": "Telugu", "en-IN": "Indian English"}

PRICE = {
    "hi-IN": {"month": "₹{0} महीना", "day": "₹{0} रोज़", "visit": "एक विज़िट का ₹{0}", "piece": "एक का ₹{0}", "job": "total ₹{0}"},
    "te-IN": {"month": "నెలకు ₹{0}", "day": "రోజుకు ₹{0}", "visit": "ఒక విజిట్‌కి ₹{0}", "piece": "ఒక్కోటి ₹{0}", "job": "మొత్తం ₹{0}"},
    "en-IN": {"month": "₹{0} a month", "day": "₹{0} a day", "visit": "₹{0} a visit", "piece": "₹{0} each", "job": "₹{0} in total"},
}
HOW_MUCH = {
    "hi-IN": {"month": "महीने का कितना है?", "day": "एक दिन का कितना?", "visit": "एक विज़िट का कितना?", "piece": "एक का कितना?", "job": "total कितना लगेगा?"},
    "te-IN": {"month": "నెలకి ఎంత అండి?", "day": "రోజుకు ఎంత అవుతుంది అండి?", "visit": "ఒక విజిట్‌కి ఎంత అవుతుంది అండి?", "piece": "ఒక్కోటి ఎంత అండి?", "job": "మొత్తం ఎంత అండి?"},
    "en-IN": {"month": "how much is it a month?", "day": "how much is it a day?", "visit": "how much is one visit?", "piece": "how much is one?", "job": "how much in total?"},
}
# What an extra charge is for, as a question
CHARGE_PER = {
    "hi-IN": {"month": "एक बार का है या हर महीने का", "day": "एक बार का है या हर दिन का", "visit": "एक बार का है या हर विज़िट का", "piece": "एक बार का है या हर एक का", "job": "एक ही बार का है ना"},
    "te-IN": {"month": "ఒకసారేనా, ప్రతి నెలా", "day": "ఒకసారేనా, ప్రతి రోజూ", "visit": "ఒకసారేనా, ప్రతి విజిట్‌కీ", "piece": "ఒకసారేనా, ఒక్కోదానికీ", "job": "ఒకసారే కదా"},
    "en-IN": {"month": "is it one time or every month", "day": "is it one time or every day", "visit": "is it one time or every visit", "piece": "is it one time or for each one", "job": "is it just one time"},
}
# Said after "how much is the deposit?" for something paid by the month. Their answer still has to give the amount
A_MONTH_AT_MOST = {"hi-IN": "एक महीने के rent से ज़्यादा तो नहीं ना?", "te-IN": "ఒక నెల అద్దె కంటే ఎక్కువ కాదు కదా?", "en-IN": "Not more than a month's rent, right?"}
# For something rented by the month: nobody takes it unseen. Last on the list, and the user can take it out
COME_AND_SEE = {"hi-IN": "और देखने के लिए कब आ सकते हैं?", "te-IN": "చూడటానికి ఎప్పుడు రావచ్చు అండి?", "en-IN": "When can someone come and see it?"}
WITH = {"hi-IN": "{0} मिलाके", "te-IN": "{0} కలిపి", "en-IN": "including {0}"}
WITHOUT = {"hi-IN": "{0} छोड़कर", "te-IN": "{0} కాకుండా", "en-IN": "not including {0}"}
WITH_ALL = {"hi-IN": "सब मिलाके {0}", "te-IN": "అన్నీ కలిపి {0}", "en-IN": "{0} with everything"}
# New: they gave a total for everything, and then a lower price without a word about the rest
IS_IT_ALL = {"hi-IN": "सब मिलाके {0}?", "te-IN": "అన్నీ కలిపి {0} అండి?", "en-IN": "Is that {0} with everything?"}
# New: they said yes for one of the charges, and we ask about the others by name
IS_IT_WITH = {"hi-IN": "{1} मिलाके {0}?", "te-IN": "{1} కలిపి {0} అండి?", "en-IN": "Is that {0} including {1}?"}
# What is never in an amount is said with every amount that leaves it out: electricity by the meter, a joining fee, parts if they are needed
PARTS_OF = {"hi-IN": ("{0} और {1}, मिलाके {2}", "{0} ₹{1}"), "te-IN": ("{0}, {1}, కలిపి {2}", "{0} ₹{1}"), "en-IN": ("{0} plus {1}, {2}", "₹{1} for {0}")}
SEPARATE = {"hi-IN": "{0} अलग", "te-IN": "{0} విడిగా", "en-IN": "{0} separate"}
IF_NEEDED = {"hi-IN": "{0} लगे तो", "te-IN": "{0} అవసరమైతే", "en-IN": "{0} if needed"}
EXTRA_IF_NEEDED = {"hi-IN": "{0} लगे तो अलग", "te-IN": "{0} అవసరమైతే విడిగా", "en-IN": "{0} extra if needed"}
FOR_THE_WORK = {"hi-IN": "काम का {0}", "te-IN": "పనికి {0}", "en-IN": "{0} for the work"}
BESIDE = {"hi-IN": "{1}, {0}", "te-IN": "{1}, {0}", "en-IN": "{0}, {1}"}
AND = {"hi-IN": " और ", "te-IN": ", ", "en-IN": " and "}
CAN_YOU = {
    "hi-IN": {"thing": "मिल जाएगा?", "service": "हो जाएगा?"},
    "te-IN": {"thing": "ఇప్పుడు మీ దగ్గర ఉందా అండి?", "service": "చేయగలరా అండి?"},
    "en-IN": {"thing": "Do you have one?", "service": "Can you do that?"},
}

# Nobody we call hears about the person this is for unless they ask: the lines leave them out, and never say "I need".
# A list holds different ways to say the same thing. The nth one means the same in every language.
LINES = {
    # Short and spoken. {amount} is said without "a month", {theirs} is what they just asked.
    "hi-IN": {
        "open": "नमस्ते जी, {who} के लिए {in_area}{want} चाहिए{when}। मैं उनकी AI assistant हूँ, call record हो रही है। {can_you}",
        "open_practice": "हैलो, {in_area}{want} चाहिए{when}। {can_you}",
        "hello_again_practice": "हैलो, अभी थोड़ी देर पहले बात हुई थी ना।",
        "hello_again": "नमस्ते, {who} के लिए फिर से call कर रही हूँ। मैं AI assistant हूँ, call record हो रही है।",
        "available": "मतलब, {in_area}{want} चाहिए{when}। {can_you}",
        "price": ["{how_much}", "और {how_much}"],
        "covers": ["{item}, सब included है ना?", "इसमें {item} भी है ना?", "मतलब {item}, सब मिलाके ना?", "{item} इसी में है ना?"],
        "item": ["{item} included है, या extra?", "{item} भी इसी में ना?"],
        "cost": ["{item} का extra कितना?", "और {item} का कितना?"],
        "all_in": ["सब मिलाके कितना पड़ेगा?", "मतलब सब जोड़के total कितना?"],
        "meter": "Current meter से है, या हर महीने fixed?",
        "charge_amount": "वो extra charge कितना है, और {charge_per}?",
        "reason": ["{reason} थोड़ा कम करो।", "{reason} थोड़ा कम हो जाएगा?", "{reason} इस पर कुछ कम होगा?", "{reason} तो थोड़ा कम कर दो।"],
        "rival": ["नहीं, {amount} में हो जाता है, हमको मालूम है। दूसरी जगह {covers} यही बोला है।", "एक और जगह {covers} {amount} बोला है। उससे कम हो जाएगा?", "अभी एक जगह बात हुई, {covers} {amount} बोल रहे हैं। आपका कितना होगा?", "दूसरी जगह {amount} चल रहा है, {covers}। थोड़ा नीचे आओ ना।", "दूसरी जगह {amount} बोल रहे हैं, {covers}। उससे कम करो।"],
        "group": ["{many} हैं ना। {each} कितना कम हो जाएगा?", "एक नहीं, {many} हैं। {each} rate थोड़ा कम लगाओ।"],
        "changed": ["पहले आपने {thing} {before} बताया था, अभी {after}। कौन सा सही है?", "{thing} पहले {before} बोला था ना, अब {after}। सही वाला कौन सा है?"],
        "either": "{before} है या {after}?",
        "for_one": "{amount}, ये {each} है, या {count} का मिलाके?",
        "why_not": ["वहाँ {amount} में दे रहे हैं, आप क्यों नहीं?", "वहाँ तो {amount} में हो रहा है। आपके यहाँ क्यों नहीं?"],
        "own_quote": ["हमारे पास एक quote पहले से है, {covers} {amount}। उससे कम करो।", "एक quote है हमारे पास, {covers} {amount}। उससे कम हो जाएगा?"],
        "own_why_not": "हमारे पास {amount} का quote है ना। आप उससे कम क्यों नहीं?",
        "own_price": "हमारे पास {amount} का एक quote है। उससे कम में हो जाएगा?",
        "own_old": "कुछ दिन पहले {amount} का quote मिला था। उससे कम में हो जाएगा?",
        "your_total": "{covers} आपका {amount} पड़ रहा है।",
        "budget": ["{covers} {amount} हो जाए तो बात बन जाए। हो जाएगा?", "{covers} {amount} सोचा था। इतने में कर दो ना।"],
        "waive": ["चलो, rate वही रखो। बस वो ऊपर वाला charge हटा दो।", "Rate ठीक है। वो ऊपर वाला charge रहने दो ना।"],
        "ease": "चलो, rate वही रखो। {less}",
        "confirm": ["तो {price}, {covers}। पक्का?", "{price}, {covers}। Final?", "तो {price}, {covers}। ठीक?"],
        "confirm_extra": ["तो {price}, {covers}, और {extra} अलग। पक्का?"],
        "bye": "ठीक है, thank you जी। नमस्ते।",
        "too_high": "हमने जितना सोचा था, उससे ज़्यादा है। Thank you, नमस्ते।",
        "bye_none": "कोई बात नहीं, thank you। नमस्ते।",
        "bye_stop": "ठीक है, अब call नहीं आएगा। Thank you, नमस्ते।",
        "bye_ai": "कोई बात नहीं, समझ गई। Thank you, नमस्ते।",
        "ai_reason": "मैं AI ही हूँ, और call record हो रही है। {reason} बस दो minute लगेंगे। चलेगा?",
        "again": ["आवाज़ कट गई। एक बार फिर बोलना?", "ठीक से सुनाई नहीं दिया। फिर से बताइए?"],
        "am_ai": "मैं AI assistant हूँ, {who} के लिए call कर रही हूँ, और ये call record हो रही है।",
        "for_who": "{who} के लिए है।",
        "dont_know": "ये नहीं पता, पूछना पड़ेगा।",
        "you_first": "पहले आप rate बताओ।",
        "no_address": "Address और number अभी नहीं दे सकती।",
        "no_booking": "Booking और payment मैं नहीं कर सकती।",
        "ok": ["ठीक है।", "अच्छा।", "हाँ, ठीक।"],
        "high": ["{theirs}? ज़्यादा है ये तो।", "{theirs}? बहुत ज़्यादा है।"],
        "good": ["हाँ, ये ठीक है।", "ठीक है।"],
        "down": ["{theirs}? थोड़ा और।", "{theirs}? नहीं नहीं।"],
        "held": ["ठीक है।", "चलो, समझ गई।"],
        "same": ["समझ गई।", "ठीक है।"],
        "available_short": "मतलब, {can_you}",
        "counter": ["नहीं, {covers} {amount} में करो।", "{reason} {covers} {amount} कर दो ना।", "{reason} {covers} {amount} में हो जाएगा?", "सीधी बात, {covers} {amount}। हो जाएगा?", "{covers} {amount} कर दो।"],
        "climb": ["चलो, {amount}। इतने में कर दो।", "ठीक है, थोड़ा मैं बढ़ती हूँ। {amount}?", "थोड़ा आपने कम किया, थोड़ा मैं बढ़ाती हूँ। {amount}?", "अच्छा, {amount}। इतने में ठीक है ना?"],
        "push": ["अभी भी ज़्यादा है। और कम करो।", "इतने में मुश्किल है। एक बार और देखो ना।", "थोड़ी गुंजाइश तो होगी ना। और कम हो जाएगा?", "थोड़ा और कम करो।"],
        "include": ["चलो, rate यही। {item} इसी में कर दो।", "ठीक है, rate वही। {item} भी दे दो इसी में।", "Rate रहने दो। {item} हो जाएगा इसी में?", "चलो, rate वही। {item} तो दे दो।"],
        "went_up": ["अभी तो {before} बोला था। अब {amount} कैसे?", "पहले {before} बोला था ना? अब {amount}?"],
        "walk_over": ["ठीक है, रहने दो। मैं देख लेती हूँ।", "इतना नहीं हो पाएगा। फिर रहने दो।"],
        "walk_less": ["दूसरी जगह इससे कम में हो रहा है। रहने दो फिर।", "इससे कम में दूसरी जगह मिल रहा है। फिर रहने दो।"],
        "walk_same": ["इतने में तो दूसरी जगह भी हो रहा है। रहने दो फिर।", "यही rate दूसरी जगह भी है। फिर रहने दो।"],
        "details": "{details}। सही है ना?",
        "left": ["ठीक है, thank you। नमस्ते।", "कोई बात नहीं, thank you। नमस्ते।"],
    },
    "te-IN": {
        "open": "నమస్తే అండి, {who} కోసం {in_area}{want} కావాలి{when}. నేను వాళ్ళ AI assistant-ని, call record అవుతోంది. {can_you}",
        "open_practice": "నమస్తే అండి, {in_area}{want} కావాలి{when}. {can_you}",
        "hello_again_practice": "నమస్తే అండి, ఇందాక మాట్లాడాను కదా.",
        "hello_again": "నమస్తే అండి, {who} కోసం మళ్ళీ call చేస్తున్నాను. నేను AI assistant-ని, call record అవుతోంది.",
        "available": "అదే అండి, {in_area}{want} కావాలి{when}. {can_you}",
        "price": ["{how_much}", "మరి {how_much}"],
        "covers": ["{item}, అన్నీ ఇందులోనే కదా?", "ఇందులో {item} వచ్చేసినట్టే కదా?", "అంటే {item}, అన్నీ కలిపే కదా?", "{item} ఇందులోనే కదా?"],
        "item": ["{item} ఇందులోనేనా, లేక విడిగానా?", "ఇందులో {item} కూడా వచ్చేసినట్టేనా?"],
        "all_in": ["అన్నీ కలిపి ఎంత అవుతుంది?", "అంటే మొత్తం కలిపి ఎంత అండి?"],
        "cost": ["{item} విడిగా ఎంత అండి?", "మరి {item} కి ఎంత తీసుకుంటారు?"],
        "meter": "కరెంట్ meter ప్రకారమా, లేక నెలకి fixed ఆ అండి?",
        "charge_amount": "ఆ విడి charge సరిగ్గా ఎంత అండి, {charge_per}?",
        "reason": ["{reason} కొంచెం తగ్గించండి.", "{reason} కొంచెం తగ్గుతుందా అండి?", "{reason} దీని మీద ఏమైనా తగ్గుతుందా?", "{reason} కాబట్టి కొంచెం తగ్గించండి."],
        "rival": ["లేదండి, {price} కి అవుతుంది, మాకు తెలుసు. ఇంకో చోట {covers} అదే చెప్పారు.", "చూడండి, ఇంకో చోట {covers} {price} చెప్పారు. మీరు అంతకంటే తక్కువకి ఇవ్వగలరా?", "ఇంకో చోట మాట్లాడాను, {covers} {price} అంటున్నారు. మీరు ఎంతకి చేయగలరు?", "వేరే చోట {covers} {price}. మీరు తగ్గిస్తారా?", "వేరే చోట {covers} {price} చెప్పారు. మీరు అంతకంటే తగ్గించండి."],
        "group": ["{many} కదా. {each} ఎంత తగ్గిస్తారు?", "ఒకటే కాదు, {many}. {each} rate కొంచెం తగ్గించండి."],
        "changed": ["ముందు {thing} {before} అన్నారు, ఇప్పుడు {after} అంటున్నారు. ఏది కరెక్ట్ అండి?", "{thing} ముందు {before} అన్నారు కదా, ఇప్పుడు {after}. ఏది సరైనది?"],
        "either": "{before}, లేక {after}?",
        "for_one": "{amount}, ఇది {each}, లేక {count} కలిపా?",
        "why_not": ["అక్కడ {price} కి ఇస్తున్నారు, మీరు ఎందుకు ఇవ్వరు?", "అక్కడ {price} కి అవుతోంది. మీకు ఎందుకు కుదరదు అండి?"],
        "own_quote": ["మా దగ్గర ఇప్పటికే ఒక quote ఉంది, {covers} {price}. అంతకంటే తగ్గించండి.", "ఒక quote ఉంది మా దగ్గర, {covers} {price}. అంతకంటే తక్కువకి అవుతుందా?"],
        "own_why_not": "మా దగ్గర {price} quote ఉంది కదా. మీకు ఎందుకు కుదరదు?",
        "own_price": "మా దగ్గర {price} కి ఒక quote ఉంది. అంతకంటే తక్కువకి అవుతుందా?",
        "own_old": "కొన్ని రోజుల క్రితం {price} కి quote వచ్చింది. అంతకంటే తక్కువకి అవుతుందా?",
        "your_total": "{covers} మీది {price} పడుతోంది.",
        "budget": ["{covers} {price} అయితే కుదిరిపోతుంది. అవుతుందా అండి?", "{covers} {price} అనుకున్నాం. అంతకి ఇవ్వండి అండి?"],
        "waive": ["సరే, rate అదే ఉంచండి. కానీ ఆ పైన charge తీసేయండి.", "Rate సరే. ఆ పైన charge వదిలేయండి అండి?"],
        "ease": "సరే, rate అదే ఉంచండి. {less}",
        "confirm": ["అయితే {covers} {price}, ఖాయమేనా?", "{covers} {price}, final?", "అయితే {covers} {price}, సరేనా?"],
        "confirm_extra": ["అయితే {covers} {price}, విడిగా {extra}, ఖాయమేనా?"],
        "bye": "సరే అండి, thank you. ఉంటాను.",
        "too_high": "మేము అనుకున్న దానికన్నా ఎక్కువ అండి. Thank you, ఉంటాను.",
        "bye_none": "పర్వాలేదు అండి, thank you. ఉంటాను.",
        "bye_stop": "సరే అండి, మళ్ళీ call చేయము. Thank you, ఉంటాను.",
        "bye_ai": "పర్వాలేదు అండి, అర్థమైంది. Thank you, ఉంటాను.",
        "ai_reason": "అవునండి, నేను AI-నే, call record అవుతోంది. {reason} రెండు నిమిషాలే పడుతుంది. పర్వాలేదా?",
        "again": ["Voice కట్ అయింది. ఇంకోసారి చెప్తారా?", "Sorry అండి, సరిగ్గా వినపడలేదు. మళ్ళీ చెప్పండి?"],
        "am_ai": "నేను AI assistant-ని అండి, {who} కోసం call చేస్తున్నాను, ఈ call record అవుతోంది.",
        "for_who": "{who} కోసం అండి.",
        "dont_know": "అది నాకు తెలియదు అండి, అడగాలి.",
        "you_first": "ముందు మీరు rate చెప్పండి.",
        "no_address": "Address, number ఇప్పుడు ఇవ్వలేను అండి.",
        "no_booking": "Booking, payment నేను చేయలేను అండి.",
        "ok": ["సరే అండి.", "ఓకే.", "ఆ, సరే."],
        "high": ["{theirs}? ఇది ఎక్కువే అండి.", "{theirs}? చాలా ఎక్కువ అండి."],
        "good": ["ఆ, ఇది బాగుంది.", "సరే అండి."],
        "down": ["{theirs}? ఇంకొంచెం అండి.", "{theirs}? లేదు లేదు."],
        "held": ["సరే అండి.", "అర్థమైంది."],
        "same": ["అర్థమైంది.", "సరే అండి."],
        "available_short": "అంటే, {can_you}",
        "counter": ["లేదండి, {covers} {price} కి చేయండి.", "{reason} {covers} {price} అయితే అవుతుందా అండి?", "{reason} {covers} {price} కి కుదురుతుందా?", "సూటిగా చెప్పాలంటే {covers} {price}. అవుతుందా?", "{covers} {price} చేయండి."],
        "climb": ["సరే, {price}. అంతకి చేయండి.", "సరే, నేను కొంచెం పెంచుతాను. {price} కి అవుతుందా?", "మీరు కొంచెం తగ్గారు, నేను కొంచెం పెరిగాను. {price}?", "సరే, {price}. అంతకి ఓకేనా?"],
        "push": ["ఇది ఇంకా ఎక్కువే. ఇంకొంచెం తగ్గించండి.", "అంతకి కష్టం అండి. ఇంకొంచెం చూడండి?", "కొంచెం వీలు ఉంటుంది కదా. ఇంకొంచెం తగ్గుతుందా?", "ఇంకొంచెం తగ్గించండి."],
        "include": ["సరే, rate అదే ఉంచండి. {item} ఇందులోనే చేయండి.", "సరే, rate అదే. {item} కూడా ఇందులోనే ఇవ్వండి అండి?", "Rate అలాగే ఉండనివ్వండి. అందులోనే {item} అవుతుందా?", "సరే, rate అదే. {item} ఇందులోనే చేస్తారా?"],
        "went_up": ["ఇప్పుడే {before} అన్నారు. ఇప్పుడు {price} ఎలా?", "ముందు {before} అన్నారు కదా? ఇప్పుడు {price} అయిందా?"],
        "walk_over": ["సరే అండి, వదిలేయండి. నేను చూసుకుంటాను.", "అంత అవ్వదు అండి. అయితే వద్దులెండి."],
        "walk_less": ["వేరే చోట ఇంతకంటే తక్కువకి అవుతోంది. అయితే వదిలేద్దాం.", "ఇంతకంటే తక్కువకి వేరే చోట దొరుకుతోంది అండి. అయితే వద్దులెండి."],
        "walk_same": ["ఇంతకి వేరే చోట కూడా అవుతోంది. అయితే వదిలేద్దాం.", "ఇదే rate వేరే చోట కూడా ఉంది అండి. అయితే వద్దులెండి."],
        "details": "{details}. సరేనా?",
        "left": ["సరే అండి, thank you. ఉంటాను.", "పర్వాలేదు అండి, thank you. ఉంటాను."],
    },
    "en-IN": {
        "open": "Hi, I'm looking for {want}{in_area}{when}, for {who}. I'm their AI assistant, and this call is recorded. {can_you}",
        "open_practice": "Hi, I'm looking for {want}{in_area}{when}. {can_you}",
        "hello_again_practice": "Hi, we spoke a little while ago.",
        "hello_again": "Hi, I'm calling again for {who}. I'm the AI assistant, and this call is recorded.",
        "available": "So, I'm looking for {want}{in_area}{when}. {can_you}",
        "price": ["{how_much}", "And {how_much}"],
        "covers": ["{item}, that's all in it, right?", "That already has {item} in it, no?", "So {item}, all together, right?", "{item} in that, right?"],
        "item": ["Is {item} in that, or extra?", "And that includes {item}, right?"],
        "all_in": ["All together, how much will it come to?", "So with everything added up, how much is it?"],
        "cost": ["How much more is {item}?", "And how much do you take for {item}?"],
        "meter": "Is electricity by the meter, or a fixed amount a month?",
        "charge_amount": "That extra charge, how much is it exactly, and {charge_per}?",
        "reason": ["{reason} Bring it down a little.", "{reason} Could you bring it down a bit?", "{reason} Can something come off for that?", "{reason} So bring it down a little."],
        "rival": ["No, it can be done for {price}, we know that. Another place said exactly that, {covers}.", "See, another place told us {price}, {covers}. Can you do better than that?", "I spoke to another place, they're saying {price}, {covers}. What can you do?", "Another place is at {price}, {covers}. Will you come down?", "Another place said {price}, {covers}. Go below that."],
        "group": ["There are {many}. How much less can you do {each}?", "It's not just one, there are {many}. Give a lower rate {each}."],
        "changed": ["Earlier you said {thing} {before}, and now {after}. Which one is right?", "Before, it was {thing} {before}, and now it's {after}. Which should I note?"],
        "either": "Is it {before} or {after}?",
        "for_one": "{amount}, is that {each}, or for all {count}?",
        "why_not": ["They're giving it for {amount} there. Why not you?", "It's {amount} there. Why can't you do it?"],
        "own_quote": ["We already have a quote, {price}, {covers}. Go below that.", "We have one quote already, {price}, {covers}. Can you do better than that?"],
        "own_why_not": "We do have a quote for {price}. Why not less than that?",
        "own_price": "We have a quote for {price}. Can you go below that?",
        "own_old": "Some days ago we got a quote for {price}. Can you go below that?",
        "your_total": "Yours is coming to {price}, {covers}.",
        "budget": ["If it's {amount}, {covers}, it works. Can you do that?", "The idea was {amount}, {covers}. Can you do it for that?"],
        "waive": ["Fine, keep the rate. But drop that extra charge.", "The rate is fine. Will you leave out that extra charge?"],
        "ease": "Fine, keep the rate. {less}",
        "confirm": ["So that's {price}, {covers}. Fixed?", "{price}, {covers}. Final?", "So that's {price}, {covers}. Right?"],
        "confirm_extra": ["So that's {price}, {covers}, and {extra} extra on top. Fixed?"],
        "bye": "Thank you, bye.",
        "too_high": "That's more than we hoped. Thank you, bye.",
        "bye_none": "No problem, thank you. Bye.",
        "bye_stop": "Okay, we won't call again. Thank you, bye.",
        "bye_ai": "No problem, I understand. Thank you, bye.",
        "ai_reason": "Yes, I'm an AI, and this call is recorded. {reason} It'll only take two minutes. Is that okay?",
        "again": ["Your voice cut out. Could you say that again?", "I didn't hear that properly. Once more?"],
        "am_ai": "I'm an AI assistant calling for {who}, and this call is recorded.",
        "for_who": "It's for {who}.",
        "dont_know": "I don't know that one, I'll have to ask.",
        "you_first": "You tell me the rate first.",
        "no_address": "I can't give the address or number right now.",
        "no_booking": "I can't do the booking or payment.",
        "ok": ["Okay.", "Alright.", "Yes, okay."],
        "high": ["{theirs}? That's high.", "{theirs}? That's a lot."],
        "good": ["Yes, that's fine.", "Okay."],
        "down": ["{theirs}? A bit more.", "{theirs}? No, no."],
        "held": ["Okay.", "I understand."],
        "same": ["I understand.", "Alright."],
        "available_short": "So, {can_you}",
        "counter": ["No, make it {amount}, {covers}.", "{reason} Can it be {amount}, {covers}?", "{reason} Is {amount} possible, {covers}?", "Straight away, {amount}, {covers}. Can you do it?", "Make it {amount}, {covers}."],
        "climb": ["Okay, {amount}. Do it for that.", "Alright, I'll come up a little. {amount}, can you do that?", "You came down a little, I'll go up a little. {amount}?", "Okay, {amount}. Is that fine?"],
        "push": ["That's still high. Bring it down more.", "That's difficult. Can you look at it once more?", "There must be a little room. Can it come down some more?", "Bring it down a little more."],
        "include": ["Fine, keep the rate. Put {item} in it.", "Okay, the same rate. Will you give {item} in that too?", "Leave the rate. Can {item} be part of it?", "Alright, the same rate. Will you include {item}?"],
        "went_up": ["You said {before} just now. How is it {price}?", "Earlier you said {before}, no? Now it's {price}?"],
        "walk_over": ["Okay, leave it. I'll find someone.", "That's too much. We'll leave it then."],
        "walk_less": ["Another place is doing it for less. Let's leave it then.", "It's available for less at another place. We'll leave it then."],
        "walk_same": ["Another place is doing it for the same. Let's leave it then.", "Another place has the same rate. We'll leave it then."],
        "details": "So {details}. Right?",
        "left": ["Okay, no problem. Thank you, bye.", "Alright, thank you. Bye."],
    },
}
IN_AREA = {"hi-IN": "{0} में ", "te-IN": "{0}లో ", "en-IN": " in {0}"}
# "Who is this?", "are you a robot?", "is this a real person?": answered by a fixed line, whatever the model made of it.
ASKS_WHO = re.compile(r"\bwho(?:'s| is| am i| are)? (?:this|that|you|calling|speaking|talking)\b|\bwho(?:'s| is) (?:on the (?:line|phone)|there)\b|\byour name\b|"
                      r"\b(?:are|r) (?:you|u) (?:even |really |actually )?(?:an? |some |the )?(?:real\b|human|person|robot|bot\b|machine|ai\b|computer|recording|chatbot)|\b(?:is (?:this|it)|this is|am i (?:talking|speaking) (?:to|with)) (?:an? |some |the )?(?:real (?:person|human|man|woman)|human|person|robot|bot\b|machine|ai\b|computer|recorded|recording)|\byou(?:'re| are) (?:an? )?(?:robot|bot\b|machine|ai\b|computer)|"
                      r"\b(?:kaun|kon) (?:bol|baat|hai|ho|hain)|\baap kaun|\b(?:aap|tum|ye|yeh) (?:ek )?(?:robot|machine|ai|insaan|computer)\b|"
                      r"कौन (?:बोल|बात|हैं|है|हो)|(?:आप|तुम) कौन|आपका नाम|(?:आप|तुम|ये|यह) (?:कोई |एक |सच में |असली )*(?:रोबोट|रोबो|मशीन|इंसान|इन्सान|आदमी|AI|एआई|ए आई|robot|machine|bot|computer|कंप्यूटर)|(?:असली|सच में) (?:इंसान|इन्सान|आदमी)|रोबोट|"
                      r"ఎవరు (?:మాట్లాడ|అండి|మీరు|call|కాల్|ఫోన్)|ఎవరండి|మీరు ఎవరు|మీ పేరు|మీరు (?:ఒక |నిజంగా |అసలు )*(?:రోబో|మెషిన్|మనిషే|మనిషి|AI|ఏఐ|robot|machine|bot|computer|కంప్యూటర్)|నిజమైన మనిషి|రోబో", re.I)
ASKS_RECORDED = re.compile(r"\brecord(?:ed|ing|s)?\b|रिकॉर्ड|रिकार्ड|రికార్డ", re.I)
FOR_WHOM = re.compile(r"\bwho(?:m|'s| is| are)?\b[^.?!]{0,30}\bfor\b|\bfor who(?:m)?\b|\bkis ?ke (?:liye|lie)\b|किस ?के (?:लिए|लिये)|किसको चाहिए|ఎవరి (?:కోసం|కి)|ఎవరికి", re.I)
SOMEONE = {"hi-IN": "एक जन", "te-IN": "ఒకరి", "en-IN": "someone"}

for _g, _t in TONGUES.items():
    LINES[_g], PRICE[_g], HOW_MUCH[_g], CHARGE_PER[_g], CAN_YOU[_g] = (_t[k] for k in ("lines", "price", "how_much", "charge_per", "can_you"))
    WITH[_g], WITHOUT[_g], AND[_g], SOMEONE[_g], IN_AREA[_g] = (_t[k] for k in ("with_", "without", "and_", "someone", "in_area"))
VOICES |= MORE_VOICES
LANGUAGES |= NAMES
NEW = tuple(TONGUES)                    # nobody who grew up with them has checked the lines yet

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


ALONE = re.compile(r"₹?(\d[\d,]*\d{3})(?:, (?!.*\d{3})[^₹]*)?$")            # "16000, 2 months", but not "7000 to 10000"
DETAIL_LABEL = {"coming today": {"hi-IN": "आज", "te-IN": "ఈరోజు"}}


def detail_text(lang: str, label: str, answer: str) -> str | None:
    """"warranty 60 दिन": the one number in an answer, to read back. Numbers are misheard most easily. None if there is no single one."""
    if len(label.split()) > 3 or not ALONE.match(answer.strip(" .")) and len(re.findall(r"\d[\d,]*", answer.replace(":", ""))) != 1:
        return None
    label = DETAIL_LABEL.get(label.lower(), {}).get(lang) or (label if re.match(r"[A-Z]{2}", label) else label[:1].lower() + label[1:])
    if m := ALONE.match(answer.strip(" .")):
        return f"{label} ₹{rupees(int(m[1].replace(',', '')))}"
    if m := re.search(r"\b(\d+)[ -](day|week|month|year|hour)s?\b", answer, re.I):
        unit = ("day", "week", "month", "year", "hour").index(m[2].lower())
        return f"{label} {m[1]} {(UNITS_ONE.get(lang) or UNITS[lang])[unit] if m[1] == '1' else UNITS[lang][unit]}"
    if m := re.search(r"\b(\d{1,2})(?::(\d\d))? ?([ap])\.?m\b", answer, re.I):
        return f"{label} {m[1]}{':' + m[2] if m[2] and m[2] != '00' else ''} {m[3].lower()}m"
    if m := re.search(r"(?:₹|rs\.? ?)(\d[\d,]*)|(\d[\d,]*) (?:rupees|rs)|^(\d[\d,]{2,})$", answer.strip(" ."), re.I):
        return f"{label} ₹{rupees(int((m[1] or m[2] or m[3]).replace(',', '')))}"
    return None


DINNER = re.compile(r"\bdinner\b|డిన్నర్|डिनर", re.I)


def telugu_visit(text: str, lang: str, about: str = "") -> str:
    """'ఒక విజిట్‌కి' becomes 'ఒక్క dinner కి' only where the talk is about a dinner."""
    return text.replace("ఒక విజిట్‌కి", "ఒక్క dinner కి") if lang == "te-IN" and DINNER.search(about) else text


def price_text(lang: str, amount: int, per: str, about: str = "") -> str:
    return telugu_visit(PRICE[lang][per].format(rupees(amount)), lang, about)


def in_parts(lang: str, price: int, extras: list[tuple[str, int]], whole: str) -> str:
    """"₹8,800 plus ₹1,500 for food, ₹10,300 a month": their own price first, then what it comes to."""
    first, one = PARTS_OF.get(lang, ("{0}, {1}", "{0} ₹{1}"))
    named = together(lang, [one.format(name, rupees(cost)) for name, cost in extras])
    return first.format(f"₹{rupees(price)}", named, whole) if lang in PARTS_OF else f"₹{rupees(price)} + {named} = {whole}"


def not_total(lang: str, text: str) -> str:
    """"₹1,000 for the work": a price that leaves something out is never called the total."""
    before, after = PRICE[lang]["job"].split("₹{0}")
    return re.sub(rf"{re.escape(before)}(₹[\d,]+){re.escape(after)}", lambda m: FOR_THE_WORK.get(lang, "{0}").format(m[1]), text) if before + after else text


def covers_text(lang: str, inside: list[str], outside: list[str]) -> str:
    """'including food', 'not including food', or both."""
    parts = [WITH[lang].format(together(lang, inside))] if inside else []
    parts += [WITHOUT[lang].format(together(lang, outside))] if outside else []
    return ", ".join(parts)


def in_area(lang: str, area: str, needed: bool = True) -> str:
    """Not said when the thing itself names the place: "a house shift from Gachibowli to Uppal"."""
    return IN_AREA[lang].format(area) if needed else ""


def line(lang: str, name: str, pick: int = 0, caption_of: str | None = None, **blanks) -> str:
    """Fill a fixed line. An empty blank takes its comma with it. `caption_of`: the English shown under that language's line."""
    text = LINES[lang][name] if caption_of not in NEW else CAPTIONS.get(name) or LINES[lang][name]
    if isinstance(text, list):
        text = text[pick % len(text)]
    text = text.format_map({"when": "", "price": "", "covers": "", "reason": "", "amount": "", "theirs": "", **blanks} | ({"in_area": in_area(lang, blanks["area"])} if "area" in blanks and "in_area" not in blanks else {}))
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(?:,\s*)+(?=[.।?,])", "", text)
    text = re.sub(r"^[\s,]+", "", text).replace(" ,", ",").strip()
    return re.sub(r"(^|[.!?] )([a-z])", lambda m: m[1] + m[2].upper(), text) if lang == "en-IN" else text
