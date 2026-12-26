"""The answer, said aloud: fixed sentences with blanks, filled only from the result that is on the page. No model writes any of it."""
from .group import price_for_one
from .answer import shown_charges
from .charges import Charge, spoken
from .haggle import usual_for
from .lines import not_total, price_text, together

SAY = {
    "en-IN": dict(best="The best is {name}. They agreed to {price}.", loose="No one promised a price. The best one named was {price}, at {name}.", inside="Included: {items}.", outside="Not in this price: {items}.", added="Extra charges are counted in it: {items}.",
                  unclear="There is an extra charge, and the amount is not clear: {items}.", silent="They didn't say anything about: {items}. Ask before you pay.", said_yes="{name} said yes.", nobody="No one said yes this time.", no_price="No one gave a clear price this time.",
                  practice="This was a practice run. The places are AI, and the prices are made up.", charges="other charges"),
    "hi-IN": dict(best="सबसे अच्छा {name} है। वो {price} पर मान गए।", loose="किसी ने price पक्का नहीं किया। सबसे अच्छा price {name} ने बताया, {price}।", inside="इसमें included है: {items}।", outside="इस price में नहीं है: {items}।", added="Extra charge इसमें जुड़ा हुआ है: {items}।",
                  unclear="एक extra charge भी है, कितना है ये clear नहीं: {items}।", silent="इनके बारे में उन्होंने कुछ नहीं बताया: {items}। पैसे देने से पहले पूछ लीजिए।", said_yes="{name} ने हाँ कहा।", nobody="इस बार किसी ने हाँ नहीं कहा।", no_price="इस बार किसी ने clear price नहीं बताया।",
                  practice="ये practice run था। ये जगहें AI हैं और prices बनाए हुए हैं।", charges="बाकी charges"),
    "te-IN": dict(best="అన్నిటికంటే మంచిది {name}. వాళ్ళు {price} కి ఒప్పుకున్నారు.", loose="ఎవరూ price ఖాయం చేయలేదు. అన్నిటికంటే మంచి price {name} చెప్పారు, {price}.", inside="ఇందులో కలిసి ఉన్నవి: {items}.", outside="ఈ price లో లేనివి: {items}.", added="Extra charge ఇందులో కలిపాం: {items}.",
                  unclear="ఒక extra charge కూడా ఉంది, ఎంతో స్పష్టంగా చెప్పలేదు: {items}.", silent="వీటి గురించి వాళ్ళు ఏమీ చెప్పలేదు: {items}. డబ్బు ఇచ్చే ముందు అడగండి.", said_yes="{name} సరే అన్నారు.", nobody="ఈసారి ఎవరూ సరే అనలేదు.", no_price="ఈసారి ఎవరూ స్పష్టమైన price చెప్పలేదు.",
                  practice="ఇది practice run. ఈ places AI, prices ఊహించినవి.", charges="ఇతర charges"),
    "ta-IN": dict(best="இதுல சிறந்தது {name}. {price}, அதுக்கு ஒத்துக்கிட்டாங்க.", loose="யாரும் விலையை உறுதியா சொல்லல. சிறந்த விலை {name} சொன்னாங்க, {price}.", inside="இதுல சேர்ந்தது: {items}.", outside="இந்த விலையில சேராதது: {items}.", added="Extra charge இதுல சேர்த்தாச்சு: {items}.",
                  unclear="ஒரு extra charge இருக்கு, எவ்வளவுன்னு தெளிவா சொல்லல: {items}.", silent="இதைப் பத்தி அவங்க எதுவும் சொல்லல: {items}. பணம் கொடுக்கும் முன்னாடி கேளுங்க.", said_yes="{name} சரின்னு சொன்னாங்க.", nobody="இந்த தடவை யாரும் சரின்னு சொல்லல.", no_price="இந்த தடவை யாரும் தெளிவா விலை சொல்லல.",
                  practice="இது practice run. இந்த இடங்கள் AI, விலைகள் கற்பனை.", charges="மத்த charges"),
    "kn-IN": dict(best="ಎಲ್ಲಕ್ಕಿಂತ ಒಳ್ಳೆಯದು {name}. {price}, ಅದಕ್ಕೆ ಒಪ್ಪಿಕೊಂಡರು.", loose="ಯಾರೂ ಬೆಲೆ ಖಚಿತ ಮಾಡಲಿಲ್ಲ. ಒಳ್ಳೆಯ ಬೆಲೆ ಹೇಳಿದ್ದು {name}, {price}.", inside="ಇದರಲ್ಲಿ ಸೇರಿರೋದು: {items}.", outside="ಈ ಬೆಲೆಯಲ್ಲಿ ಇಲ್ಲದ್ದು: {items}.", added="Extra charge ಇದರಲ್ಲಿ ಸೇರಿದೆ: {items}.",
                  unclear="ಒಂದು extra charge ಇದೆ, ಎಷ್ಟು ಅಂತ ಸ್ಪಷ್ಟ ಇಲ್ಲ: {items}.", silent="ಇದರ ಬಗ್ಗೆ ಅವರು ಏನೂ ಹೇಳಲಿಲ್ಲ: {items}. ಹಣ ಕೊಡೋ ಮುಂಚೆ ಕೇಳಿ.", said_yes="{name} ಸರಿ ಅಂದರು.", nobody="ಈ ಸಲ ಯಾರೂ ಸರಿ ಅನ್ನಲಿಲ್ಲ.", no_price="ಈ ಸಲ ಯಾರೂ ಸ್ಪಷ್ಟವಾಗಿ ಬೆಲೆ ಹೇಳಲಿಲ್ಲ.",
                  practice="ಇದು practice run. ಈ ಜಾಗಗಳು AI, ಬೆಲೆಗಳು ಕಲ್ಪನೆ.", charges="ಬೇರೆ charges"),
    "ml-IN": dict(best="ഏറ്റവും നല്ലത് {name}. {price}, അതിന് അവർ സമ്മതിച്ചു.", loose="ആരും വില ഉറപ്പിച്ചില്ല. ഏറ്റവും നല്ല വില പറഞ്ഞത് {name}, {price}.", inside="ഇതിൽ ഉൾപ്പെട്ടത്: {items}.", outside="ഈ വിലയിൽ ഇല്ലാത്തത്: {items}.", added="Extra charge ഇതിൽ കൂട്ടിയിട്ടുണ്ട്: {items}.",
                  unclear="ഒരു extra charge ഉണ്ട്, എത്രയെന്ന് വ്യക്തമല്ല: {items}.", silent="ഇതിനെപ്പറ്റി അവർ ഒന്നും പറഞ്ഞില്ല: {items}. പണം കൊടുക്കുന്നതിന് മുമ്പ് ചോദിക്കൂ.", said_yes="{name} ശരി എന്ന് പറഞ്ഞു.", nobody="ഇത്തവണ ആരും ശരി എന്ന് പറഞ്ഞില്ല.", no_price="ഇത്തവണ ആരും വ്യക്തമായ വില പറഞ്ഞില്ല.",
                  practice="ഇത് practice run ആയിരുന്നു. ഈ സ്ഥലങ്ങൾ AI ആണ്, വിലകൾ സാങ്കൽപ്പികമാണ്.", charges="മറ്റ് charges"),
    "mr-IN": dict(best="सगळ्यात चांगलं {name}. ते {price} ला तयार झाले.", loose="कोणीही किंमत नक्की केली नाही. सगळ्यात चांगली किंमत {name} ने सांगितली, {price}.", inside="यात समाविष्ट आहे: {items}.", outside="या किमतीत नाही: {items}.", added="Extra charge यात धरला आहे: {items}.",
                  unclear="एक extra charge पण आहे, किती ते स्पष्ट नाही: {items}.", silent="याबद्दल त्यांनी काही सांगितलं नाही: {items}. पैसे देण्याआधी विचारा.", said_yes="{name} हो म्हणाले.", nobody="या वेळी कोणीही हो म्हटलं नाही.", no_price="या वेळी कोणीही स्पष्ट किंमत सांगितली नाही.",
                  practice="हा practice run होता. या जागा AI आहेत आणि किमती काल्पनिक आहेत.", charges="बाकीचे charges"),
    "bn-IN": dict(best="সবচেয়ে ভালো {name}. ওরা {price}, এতে রাজি হয়েছে।", loose="কেউ দাম পাকা করেনি। সবচেয়ে ভালো দাম বলেছে {name}, {price}।", inside="এর মধ্যে আছে: {items}।", outside="এই দামে নেই: {items}।", added="Extra charge এতে ধরা আছে: {items}।",
                  unclear="একটা extra charge আছে, কত সেটা পরিষ্কার নয়: {items}।", silent="এগুলো নিয়ে ওরা কিছু বলেনি: {items}। টাকা দেওয়ার আগে জিজ্ঞেস করে নেবেন।", said_yes="{name} হ্যাঁ বলেছে।", nobody="এবার কেউ হ্যাঁ বলেনি।", no_price="এবার কেউ পরিষ্কার দাম বলেনি।",
                  practice="এটা practice run ছিল। এই জায়গাগুলো AI, আর দামগুলো বানানো।", charges="অন্য charges"),
    "gu-IN": dict(best="સૌથી સારું {name}. એ લોકો {price} માં માની ગયા.", loose="કોઈએ ભાવ પાકો ન કર્યો. સૌથી સારો ભાવ {name} એ કહ્યો, {price}.", inside="આમાં સામેલ છે: {items}.", outside="આ ભાવમાં નથી: {items}.", added="Extra charge આમાં ગણેલો છે: {items}.",
                  unclear="એક extra charge પણ છે, કેટલો એ સ્પષ્ટ નથી: {items}.", silent="આના વિશે એમણે કંઈ ન કહ્યું: {items}. પૈસા આપતાં પહેલાં પૂછી લેજો.", said_yes="{name} એ હા પાડી.", nobody="આ વખતે કોઈએ હા ન પાડી.", no_price="આ વખતે કોઈએ સ્પષ્ટ ભાવ ન કહ્યો.",
                  practice="આ practice run હતો. આ જગ્યાઓ AI છે અને ભાવ બનાવેલા છે.", charges="બીજા charges"),
    "pa-IN": dict(best="ਸਭ ਤੋਂ ਵਧੀਆ {name} ਹੈ। ਉਹ {price} ਤੇ ਮੰਨ ਗਏ।", loose="ਕਿਸੇ ਨੇ ਰੇਟ ਪੱਕਾ ਨਹੀਂ ਕੀਤਾ। ਸਭ ਤੋਂ ਵਧੀਆ ਰੇਟ {name} ਨੇ ਦੱਸਿਆ, {price}।", inside="ਇਸ ਵਿੱਚ ਸ਼ਾਮਲ ਹੈ: {items}।", outside="ਇਸ ਰੇਟ ਵਿੱਚ ਨਹੀਂ ਹੈ: {items}।", added="Extra charge ਇਸ ਵਿੱਚ ਜੁੜਿਆ ਹੈ: {items}।",
                  unclear="ਇੱਕ extra charge ਵੀ ਹੈ, ਕਿੰਨਾ ਇਹ ਸਾਫ਼ ਨਹੀਂ: {items}।", silent="ਇਹਨਾਂ ਬਾਰੇ ਉਹਨਾਂ ਨੇ ਕੁਝ ਨਹੀਂ ਦੱਸਿਆ: {items}। ਪੈਸੇ ਦੇਣ ਤੋਂ ਪਹਿਲਾਂ ਪੁੱਛ ਲਓ।", said_yes="{name} ਨੇ ਹਾਂ ਕਿਹਾ।", nobody="ਇਸ ਵਾਰ ਕਿਸੇ ਨੇ ਹਾਂ ਨਹੀਂ ਕਿਹਾ।", no_price="ਇਸ ਵਾਰ ਕਿਸੇ ਨੇ ਸਾਫ਼ ਰੇਟ ਨਹੀਂ ਦੱਸਿਆ।",
                  practice="ਇਹ practice run ਸੀ। ਇਹ ਥਾਵਾਂ AI ਹਨ ਅਤੇ ਰੇਟ ਬਣਾਏ ਹੋਏ ਹਨ।", charges="ਬਾਕੀ charges"),
    "od-IN": dict(best="ସବୁଠୁ ଭଲ {name}। ସେମାନେ {price}, ଏଥିରେ ରାଜି ହେଲେ।", loose="କେହି ଦାମ ପକ୍କା କଲେନି। ସବୁଠୁ ଭଲ ଦାମ କହିଲେ {name}, {price}।", inside="ଏଥିରେ ଅଛି: {items}।", outside="ଏହି ଦାମରେ ନାହିଁ: {items}।", added="Extra charge ଏଥିରେ ଧରାଯାଇଛି: {items}।",
                  unclear="ଗୋଟିଏ extra charge ଅଛି, କେତେ ତାହା ସ୍ପଷ୍ଟ ନୁହେଁ: {items}।", silent="ଏହା ବିଷୟରେ ସେମାନେ କିଛି କହିଲେନି: {items}। ପଇସା ଦେବା ଆଗରୁ ପଚାରନ୍ତୁ।", said_yes="{name} ହଁ କହିଲେ।", nobody="ଏଥର କେହି ହଁ କହିଲେନି।", no_price="ଏଥର କେହି ସ୍ପଷ୍ଟ ଦାମ କହିଲେନି।",
                  practice="ଏହା practice run ଥିଲା। ଏହି ଜାଗାଗୁଡ଼ିକ AI, ଆଉ ଦାମ ମନଗଢ଼ା।", charges="ଅନ୍ୟ charges"),
}


def must_haves(brief, facts: dict | None) -> list[dict]:
    """What the user wanted in the price, and what this place said about each: included / extra / none, or None when it said nothing."""
    covers = (facts or {}).get("covers") or {}
    return [dict(id=i.id, label=i.label, **{k: (covers.get(i.id) or {}).get(k) for k in ("state", "cost", "percent")}) for i in brief.must_include]


def aloud(brief, best: dict | None, row: dict | None, facts: dict | None, lang: str) -> str:
    """`best`: the answer on the page. `row`: its place in the results. `facts`: what was noted on that call."""
    say, out = SAY[lang], []

    def add(which: str, items: list[str] = (), /, **blanks) -> None:
        if items or blanks or "{" not in say[which]:
            out.append(say[which].format(items=together(lang, list(items)), **blanks))

    if row and row["amount"]:
        counted = row["to_compare"] > row["amount"]
        add("best" if row["firm"] else "loose", name=row["place"]["name"], price=price_for_one(lang, brief, (lambda text: not_total(lang, text) if row.get("separate") else text)(price_text(lang, row["to_compare"], brief.per))))
    elif row:
        add("said_yes", name=row["place"]["name"])
    else:
        add("no_price" if best and best["title"].startswith("No one gave") else "nobody")
    if row:
        words = {i.id: i.say.get(lang, i.label) for i in brief.must_include}
        things = [(words[m["id"]], m["state"]) for m in must_haves(brief, facts)]
        usual = {t.label: t.say.get(lang, t.label) for t in usual_for(brief)}
        things += [(usual.get(u["label"], u["label"]), u["state"]) for u in row["usual"]]
        other = row["other_charges"]
        apart = [Charge(x["name"], x["amount"], x["per"]) for x in row.get("separate") or ()]
        if apart:                               # never one of the charges in the price
            texts = {shown_charges(c.text(brief.per)) for c in apart}
            other = other and ("; ".join(x for x in other.split("; ") if x not in texts) or "none")
            things = [(w, state) for w, state in things if not (state == "extra" and w == usual.get("Electricity"))] + [(spoken([c], lang, brief.per, None), "extra") for c in apart]
        extra = [other] if other and other.lower() != "none" else []
        priced = {words[m["id"]] for m in must_haves(brief, facts) if m["state"] == "extra" and (m["cost"] or m["percent"])}          # its cost is part of the price said above
        add("inside", [w for w, state in things if state == "included" or w in priced])
        add("outside", [w for w, state in things if state in ("extra", "none") and w not in priced] + (extra if row["amount"] and not counted and row["charges_clear"] else []))
        if row["amount"] and extra and counted:
            add("added", extra)
        elif extra and not row["charges_clear"]:
            add("unclear", extra)
        silent = [w for w, state in things if not state] + [q.label.lower() for q in brief.questions if q.label not in row["answers"]]
        add("silent", silent + [say["charges"]] * bool(row["amount"] and other is None))
    if best and best["kind"] == "practice":
        add("practice")
    return " ".join(out)
