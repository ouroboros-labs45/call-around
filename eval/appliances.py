"""Home appliance repair for the eval sets: AC, geyser, fridge, washing machine, RO purifier.

Each appliance has a brief built from one table row, so the demo appliance is one word (DEMO). "ac" keeps
the AC brief from caller/examples.py, so AC runs stay comparable with the ones before this change.
Every repair must cover the visit charge plus the usual fix for that fault. Unknown parts are not an item:
nobody can price them by phone, so they belong in other_charges as the shop said it.
"""
from caller.agent import Brief, Item, Question

DEMO = "geyser"                     # the appliance the second demo and the eval sets lead with

VISIT = Item("visit", "visit charge", {"hi-IN": "विज़िट चार्ज", "te-IN": "విజిట్ ఛార్జ్", "en-IN": "the visit charge"},
             ["visit", "visiting", "service charge", "विज़िट", "विजिट", "आने का", "विज़िटिंग", "విజిట్", "వచ్చినందుకు", "రావడానికి"])

# name: (fault the user reports, the usual fix as an Item, budget, place type, the name in each language)
TABLE = {
    "geyser": ("The geyser is not heating.",
               Item("element", "heating element", {"hi-IN": "हीटिंग एलिमेंट", "te-IN": "హీటింగ్ ఎలిమెంట్", "en-IN": "the heating element"},
                    ["element", "एलिमेंट", "ఎలిమెంట్", "coil", "कॉइल", "heater", "हीटर"]),
               1200, "geyser repair shop", {"hi-IN": "गीज़र", "te-IN": "గీజర్", "en-IN": "geyser"}),
    "washing": ("The washing machine is not spinning.",
                Item("belt", "drive belt", {"hi-IN": "बेल्ट", "te-IN": "బెల్ట్", "en-IN": "the drive belt"}, ["belt", "बेल्ट", "బెల్ట్"]),
                1200, "washing machine repair shop", {"hi-IN": "वॉशिंग मशीन", "te-IN": "వాషింగ్ మెషీన్", "en-IN": "washing machine"}),
    "fridge": ("The fridge is not cooling.",
               Item("gas", "gas refill", {"hi-IN": "गैस रिफ़िल", "te-IN": "గ్యాస్ రీఫిల్", "en-IN": "the gas refill"}, ["gas", "गैस", "గ్యాస్"]),
               2000, "fridge repair shop", {"hi-IN": "फ्रिज", "te-IN": "ఫ్రిజ్", "en-IN": "fridge"}),
    "ro": ("The RO purifier gives very little water.",
           Item("filter", "filter change", {"hi-IN": "फ़िल्टर", "te-IN": "ఫిల్టర్", "en-IN": "the filter change"}, ["filter", "फ़िल्टर", "फिल्टर", "ఫిల్టర్", "membrane"]),
           800, "RO service shop", {"hi-IN": "आरओ", "te-IN": "ఆర్ఓ", "en-IN": "RO purifier"}),
}

QUESTIONS = [
    Question("Coming today", "text", {"hi-IN": "आज कितने बजे तक आ जाओगे?", "te-IN": "ఈరోజు ఎన్ని గంటలకు రాగలరు అండి?", "en-IN": "By what time can someone come today?"}),
    Question("Warranty", "text", {"hi-IN": "Warranty कितने दिन की?", "te-IN": "పని మీద ఎన్ని రోజుల వారంటీ ఉంటుంది?", "en-IN": "How long is the warranty on the work?"}),
]


def brief(name: str = DEMO) -> Brief:
    if name == "ac":
        from caller.examples import AC
        return AC.brief
    fault, fix, budget, place_type, said = TABLE[name]
    return Brief(
        want=f"a {said['en-IN']} repair at home today, {fix.label} included", area="Kukatpally", budget=budget, per="job", kind="service",
        about=f"They are at home after 4 pm. {fault}", must_include=[VISIT, fix], questions=list(QUESTIONS),
        want_in={"hi-IN": f"आज ही घर पर {said['hi-IN']} रिपेयर", "te-IN": f"ఈరోజే ఇంటి దగ్గర {said['te-IN']} రిపేర్", "en-IN": f"a {said['en-IN']} repair at home today"},
        area_in={"hi-IN": "कूकटपल्ली", "te-IN": "కూకట్‌పల్లి", "en-IN": "Kukatpally"}, place_type=place_type)


def need(name: str = DEMO) -> list[str]:
    """The item ids the price has to cover."""
    return [i.id for i in brief(name).must_include]


def item_names(name: str = DEMO) -> dict:
    return {i.id: i.label for i in brief(name).must_include}
