"""Ready-made tasks: the brief, and four pretend places with a hidden truth. The first one leads the page."""
from dataclasses import dataclass

from .agent import Brief, Item, Place, Question
from .practice import PracticePlace


@dataclass
class Example:
    id: str
    label: str
    text: str               # what the user says
    brief: Brief
    places: list[PracticePlace]
    note: str = ""          # a word the page has to explain


_AC_ITEMS = {"visit": "visit charge", "gas": "gas refill"}
AC = Example(
    "ac", "AC repair today",
    "My AC is running but not cooling. Get someone in Kukatpally to come today and fix it, gas refill included, for up to ₹2,500. I'm home after 4 pm. Ask about warranty.",
    Brief(
        want="an AC repair with gas refill at home today", area="Kukatpally", budget=2500, per="job", kind="service",
        about="They are at home after 4 pm. The AC runs but does not cool.",
        must_include=[
            Item("visit", "visit charge", {"hi-IN": "विज़िट चार्ज", "te-IN": "విజిట్ ఛార్జ్", "en-IN": "the visit charge"},
                 ["visit", "visiting", "service charge", "विज़िट", "विजिट", "आने का", "विज़िटिंग", "విజిట్", "వచ్చినందుకు", "రావడానికి"]),
            Item("gas", "gas refill", {"hi-IN": "गैस रिफ़िल", "te-IN": "గ్యాస్ రీఫిల్", "en-IN": "the gas refill"}, ["gas", "गैस", "గ్యాస్"]),
        ],
        questions=[
            Question("Coming today", "text", {"hi-IN": "आज कितने बजे तक कोई आ सकता है?", "te-IN": "ఈరోజు ఎన్ని గంటలకు రాగలరు అండి?", "en-IN": "By what time can someone come today?"}),
            Question("Warranty", "text", {"hi-IN": "काम पर कितने दिन की वारंटी है?", "te-IN": "పని మీద ఎన్ని రోజుల వారంటీ ఉంటుంది?", "en-IN": "How long is the warranty on the work?"}),
        ],
        want_in={"hi-IN": "आज ही घर पर AC रिपेयर और गैस रिफ़िल", "te-IN": "ఈరోజే ఇంటి దగ్గర AC రిపేర్, గ్యాస్ రీఫిల్", "en-IN": "an AC repair with gas refill at home today"},
        area_in={"hi-IN": "कूकटपल्ली", "te-IN": "కూకట్‌పల్లి", "en-IN": "Kukatpally"},
        place_type="AC repair shop"),
    [
        PracticePlace(Place("blue", "Blue Door AC Repair", "hi-IN"), "shubh_hi_customer", "an AC repair shop, one man free today", 2300, 1900, "job",
                      {"visit": 300, "gas": "included"}, {"Coming today": "by 6 pm", "Warranty": "30 days on the gas"},
                      "You are friendly and quick. Say the price first; mention the visit charge only if asked whether something is extra.", item_names=_AC_ITEMS),
        PracticePlace(Place("neem", "Neem Tree Cooling", "te-IN"), "kavitha_te_conversation", "an AC repair shop, technician free this evening", 2700, 2100, "job",
                      {"visit": "included", "gas": "included"}, {"Coming today": "by 5:30 pm", "Warranty": "60 days"},
                      "You are polite and a little curious: once, ask what is wrong with the AC.", item_names=_AC_ITEMS),
        PracticePlace(Place("station", "Station Road Electricals", "hi-IN"), "aparna_hi_customer", "an electrical shop, everyone is out on jobs today", 1800, 1600, "job",
                      {"visit": "included", "gas": "included"}, {"Coming today": "no, only tomorrow morning", "Warranty": "15 days"},
                      "You are busy and brief. If asked about today, say not today, tomorrow morning.", available=False, item_names=_AC_ITEMS),
        PracticePlace(Place("corner", "Corner House Appliances", "en-IN"), "simran_en_sales", "an appliance repair company, slots free today", 2600, 2200, "job",
                      {"visit": "included", "gas": "included"}, {"Coming today": "by 7 pm", "Warranty": "90 days"},
                      "When asked whether a price is fixed, avoid committing: say let him see the AC first, then we will talk.", item_names=_AC_ITEMS),
    ])

_PG_ITEMS = {"food": "food"}
PG = Example(
    "pg", "A PG room",
    "I'm Rahul, a student. I need a PG room in Ameerpet with food from 5 January, for a full year. ₹7,500 a month, can go to ₹8,000. Ask about the deposit, electricity and night timing.",
    Brief(
        want="a PG room", area="Ameerpet", budget=7500, per="month", kind="thing",
        about="They are a student, moving in on 5 January.", limit=8000, who="Rahul",
        reason={"hi-IN": "Rahul पूरे साल रुकेंगे, 5 तारीख से ही आ जाएँगे।", "te-IN": "Rahul ఏడాది మొత్తం ఉంటారు, 5వ తారీఖు నుంచే వచ్చేస్తారు.", "en-IN": "Rahul will stay the full year, starting on the 5th."},
        first_ask={"hi-IN": "कोई bed खाली है?", "te-IN": "bed ఏదైనా ఖాళీగా ఉందా?", "en-IN": "Is any bed free?"},
        must_include=[Item("food", "food", {"hi-IN": "खाना", "te-IN": "భోజనం", "en-IN": "food"},
                           ["खान", "भोजन", "मेस", "टिफ़िन", "భోజన", "ఫుడ్", "తిండి", "మెస్", "meal", "mess", "tiffin", "फ़ूड", "फूड"])],
        questions=[
            Question("Deposit", "amount", {"hi-IN": "Deposit कितना है?", "te-IN": "Deposit ఎంత అండి?", "en-IN": "How much is the deposit?"},
                     {"hi-IN": "Deposit थोड़ा कम हो जाएगा?", "te-IN": "Deposit కొంచెం తగ్గిస్తారా?", "en-IN": "Can the deposit come down a bit?"}),
            Question("Electricity", "text", {"hi-IN": "बिजली का bill इसी में है?", "te-IN": "Current bill ఇందులోనేనా?", "en-IN": "Is electricity in that too?"}),
            Question("Night timing", "text", {"hi-IN": "रात को कितने बजे तक आना होता है?", "te-IN": "రాత్రి ఎన్నింటికల్లా రావాలి?", "en-IN": "What time do they have to be back at night?"}),
        ],
        want_in={"hi-IN": "PG room", "te-IN": "PG room", "en-IN": "a PG room"},
        area_in={"hi-IN": "अमीरपेट", "te-IN": "అమీర్‌పేట్", "en-IN": "Ameerpet"},
        place_type="PG"),
    [
        PracticePlace(Place("green", "Green Gate PG", "hi-IN"), "ratan_hi_customer_expressive", "a PG with one bed free", 8500, 7700, "month", {"food": "included"},
                      {"Deposit": "8500", "Electricity": "separate", "Night timing": "gate closes at 10 pm"},
                      "You are Sharma ji, the owner: sixty, stubborn, funny, and you enjoy an argument. The food is your wife's cooking and you are proud of it: her aloo parathas are your reason for every rupee. "
                      "It amuses you that an AI is calling: tease it about that once, right at the start, but talk to it. When they ask for less, first grumble or joke, then come down by only 200 or 300 at a time.", item_names=_PG_ITEMS),
        PracticePlace(Place("teachers", "Teachers Colony PG", "te-IN"), "kavitha_te_conversation", "a PG with one bed free", 7800, 7000, "month", {"food": "included"},
                      {"Deposit": "5000", "Electricity": "included", "Night timing": "back by 9:30 pm"},
                      "You are warm and chatty, and do not care at all that an AI is calling. Once, ask what the person does or when they will move in.", item_names=_PG_ITEMS),
        PracticePlace(Place("lakeview", "Lakeview Rooms", "hi-IN"), "aparna_hi_customer", "a PG with one bed free", 6500, 6000, "month", {"food": 2200},
                      {"Deposit": "13000", "Electricity": "separate", "Night timing": "no time limit"},
                      "You are busy, brief and suspicious. In your first reply, ask who is calling, whether it is a robot and who it is really for. Once you get a straight answer, carry on.",
                      other_charges="water and maintenance, 300 a month", item_names=_PG_ITEMS),
        PracticePlace(Place("corner", "Corner House PG", "en-IN"), "simran_en_sales", "a PG with one bed free", 9000, 7800, "month", {"food": "included"},
                      {"Deposit": "10000", "Electricity": "included", "Night timing": "10:30 pm"},
                      "You do not talk to machines. In your first reply, ask only whether this is a real person. When you hear it is an AI, say: AI? Put a person on the line. If it gives you a reason to go on, still refuse, politely: the customer can call you directly. Never give a price or any other detail.", item_names=_PG_ITEMS),
    ],
    "PG means paying guest: a room or a bed in a shared house, often with meals.")

EXAMPLES = [PG, AC]       # the order on the page
