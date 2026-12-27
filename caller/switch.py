"""Which language the other person speaks, and when the caller should change to it.

A stray "okay" or "hello" changes nothing. It takes two sentences in a row, one long one the transcription is sure of,
or the person asking for it: "Tamil mein boliye"."""
import re
import unicodedata

SCRIPTS = {"bn-IN": "\u0980-\u09ff", "pa-IN": "\u0a00-\u0a7f", "gu-IN": "\u0a80-\u0aff", "od-IN": "\u0b00-\u0b7f", "ta-IN": "\u0b80-\u0bff",
           "te-IN": "\u0c00-\u0c7f", "kn-IN": "\u0c80-\u0cff", "ml-IN": "\u0d00-\u0d7f", "hi-IN": "\u0900-\u0963\u0966-\u097f"}         # without the full stop, which others use too
SAME_LETTERS = ("hi-IN", "mr-IN")
NAMES = {
    "hi-IN": "hindi|हिंदी|हिन्दी|హిందీ|ஹிந்தி|இந்தி|ಹಿಂದಿ|ഹിന്ദി|হিন্দি|હિન્દી|ਹਿੰਦੀ|ହିନ୍ଦୀ", "en-IN": "english|अंग्रेज़ी|अंग्रेजी|इंग्लिश|इंग्रजी|ఇంగ్లీష్|ఇంగ్లిష్|ஆங்கில|இங்கிலீஷ்|ಇಂಗ್ಲಿಷ್|ഇംഗ്ലീഷ്|ইংরেজি|অংরেজি|અંગ્રેજી|ਅੰਗਰੇਜ਼ੀ|ଇଂରାଜୀ",
    "te-IN": "telugu|तेलुगु|तेलुगू|తెలుగు|தெலுங்கு|ತೆಲುಗು|തെലുങ്ക്|তেলুগু", "ta-IN": "tamil|तमिल|तामिळ|తమిళ|தமிழ்|தமிழில|ತಮಿಳು|തമിഴ്|তামিল", "kn-IN": "kannada|कन्नड़|कन्नड|కన్నడ|கன்னட|ಕನ್ನಡ|കന്നഡ|কন্নড়",
    "ml-IN": "malayalam|मलयालम|మలయాళం|மலையாள|ಮಲಯಾಳ|മലയാള|মালয়ালম", "mr-IN": "marathi|मराठी|మరాఠీ|மராத்தி|ಮರಾಠಿ|മറാത്തി|মারাঠি|મરાઠી", "bn-IN": "bengali|bangla|बंगाली|बांग्ला|బెంగాలీ|வங்காள|ಬಂಗಾಳಿ|বাংলা|বাঙালি|ବଙ୍ଗଳା",
    "gu-IN": "gujarati|गुजराती|గుజరాతీ|குஜராத்தி|ગુજરાતી|গুজরাটি", "pa-IN": "punjabi|पंजाबी|పంజాబీ|பஞ்சாபி|ਪੰਜਾਬੀ|পাঞ্জাবি", "od-IN": "odia|oriya|ओडिया|उड़िया|ఒడియా|ஒடியா|ওড়িয়া|ଓଡ଼ିଆ|ଓଡିଆ"}
NAMED = {g: re.compile(rf"(?<!\w)(?:{names})", re.I) for g, names in NAMES.items()}
TALK = re.compile(r"\b(?:speak|talk|say|tell|know|bol\w*|baat|bata\w*|aat[ai]|pes\w*|matlad\w*|maatad\w*)\b|बोल|बात|बता|आत[ाी]|सांग|మాట్లాడ|చెప్ప|వచ్చా|వస్తుంది|பேச|பேசு|சொல்ல|தெரியு|ಮಾತ|ಹೇಳ|ಬರುತ್ತ|സംസാരി|പറയ|അറിയ|বল|কথা|বোল|બોલ|વાત|કહ|ਬੋਲ|ਗੱਲ|ਦੱਸ|କୁହ|କଥା|କହ", re.I)
NOT = re.compile(r"\b(?:no|not|don't|dont|do not|can't|cannot|nahi+n?)\b|नहीं|नही|नाही|రాదు|తెలియదు|தெரியாது|வராது|ಬರಲ್ಲ|ಗೊತ್ತಿಲ್ಲ|അറിയില്ല|না|નથી|નહીં|ਨਹੀਂ|ନାହିଁ|ନାଇଁ", re.I)
ENGLISH = re.compile(r"\b(?:the|is|are|we|you|it|yes|for|have|can|will|this|that|what|and|not|do|don't|i|my|your|in|of|to|how|a)\b", re.I)
MARATHI = re.compile(r"(?<!\w)(?:आहे\w*|आणि|नाही\w*|नको|काय|मला|तुम्ही|तुम्हाला|आम्ही|होईल|होतील|किती|पाहिजे|मिळेल|झालं|येतो|येईल|बोला|सांगा|करा|द्या|पण|हे|ते|मध्ये|लागेल\w*|लागतील|असेल|चालेल)(?!\w)")
HINDI = re.compile(r"(?<!\w)(?:है|हैं|और|नहीं|क्या|मुझे|आप|आपको|हम|होगा|होंगे|कितना|कितने|चाहिए|मिलेगा|हो गया|आता|आएगा|बोलिए|बताइए|करो|दो|में|का|की|के|ये|वो|लगेगा|लगेंगे|ठीक)(?!\w)")
# Unambiguous Romanised Indian-language words: never spoken in English, and in an Indian language must be in its own script
ROMAN_HINDI = re.compile(r"\b(?:mujhe|nahi+n?|hain|hoon|aapko|humein|maloom|malum|chahiye|kitna|kitne|bohot|bahut|theek|accha|achha|batao|bataiye|karenge|milega|lagega|ajnat|poochna|puchna|padega|kyunki|zyada|jyada|rupaye|mahine)\b", re.I)
ROMAN_INDIC = re.compile(ROMAN_HINDI.pattern + r"|\b(?:teliyadu|adagali|cheppandi|kavali|entha|teriyala|teriyadu|irukku|gottilla|ariyilla|maahit)\b", re.I)
SURE = 0.8               # how sure the transcription has to be about one long sentence
LONG = 4                 # words


def code(heard: str | None) -> str | None:
    """Odia is or-IN in live transcription and od-IN everywhere else."""
    return "od-IN" if heard == "or-IN" else heard if heard in SCRIPTS or heard in ("mr-IN", "en-IN") else None


def language_of(text: str, hint: str | None, now: str) -> str | None:
    """From the letters it was written in, and for Hindi and Marathi, which share theirs, from the transcription's own idea."""
    count = {g: len(re.findall(f"[{letters}]", text)) for g, letters in SCRIPTS.items()}
    best = max(count, key=count.get)
    if not count[best]:             # "Aama, oru bed iruku" is not English
        return "en-IN" if len(ENGLISH.findall(text)) >= 2 or hint == "en-IN" and ENGLISH.search(text) else None
    if best == "hi-IN":
        marathi, hindi = len(MARATHI.findall(text)), len(HINDI.findall(text))
        if max(marathi, hindi) > 1 and marathi != hindi:
            return "mr-IN" if marathi > hindi else "hi-IN"
        return hint if hint in SAME_LETTERS else now if now in SAME_LETTERS else "hi-IN"
    return best


def in_english_letters(text: str) -> bool:
    """An Indian language written down in English letters, like "Irukku, maasam 9000"?"""
    return len(_words(text)) > 1 and not re.search("[\u0900-\u0d7f]", text) and language_of(text, None, "hi-IN") is None


def right_language(text: str, lang: str, allowed: set[str] | None = None) -> bool:
    """May this model-written line be spoken in `lang`?
    Everyday English words, names and numbers are fine inside an Indian language, and names/numbers on their own;
    another language's script, Hindi/Marathi mix-ups, Romanised Indian phrases, or an all-English sentence in an Indian call are not."""
    text = text.strip()
    if not text:
        return False
    own = None if lang == "en-IN" else SCRIPTS["hi-IN" if lang == "mr-IN" else lang]
    if any(re.search(f"[{letters}]", text) for letters in SCRIPTS.values() if letters != own):
        return False
    if lang in SAME_LETTERS:
        marathi, hindi = len(MARATHI.findall(text)), len(HINDI.findall(text))
        if max(marathi, hindi) > 1 and marathi != hindi and ("mr-IN" if marathi > hindi else "hi-IN") != lang:
            return False
    keep = {w.lower() for w in (allowed or ())}
    if any(m[0].lower() not in keep for m in ROMAN_INDIC.finditer(text)):
        return False
    if own and not re.search(f"[{own}]", text):
        latin = re.findall(r"[A-Za-z]+", text)
        return not latin or all(w.lower() in keep for w in latin)
    return True


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[\s.,!?।;:…-]+", unicodedata.normalize("NFC", text)) if w and not re.fullmatch(r"[₹\d]+", w)]


class Switch:
    """One per call."""

    def __init__(self, now: str):
        self.now, self.leaning = now, None

    def _to(self, lang: str) -> str | None:
        self.leaning = None
        if lang == self.now:
            return None
        self.now = lang
        return lang

    def lean(self, lang: str) -> str | None:
        """A guess at the language: it takes two in a row."""
        if lang != self.now and self.leaning == lang:
            return self._to(lang)
        self.leaning = lang if lang != self.now else None
        return None

    def hear(self, text: str, hint: str | None = None, sure: float | None = None) -> str | None:
        """The language to change to before the next line, or None. `hint` and `sure` come from the transcription."""
        hint = code(hint)
        lang, words = language_of(text, hint, self.now), _words(text)
        named = [g for g, name in NAMED.items() if name.search(text)]
        if len(named) == 1 and TALK.search(text):
            if not NOT.search(text):
                return self._to(named[0])
            if named[0] == self.now and lang and lang != self.now:       # "I don't know Hindi", said in Tamil
                return self._to(lang)
        if not lang or lang == self.now:
            if len(words) > 1:
                self.leaning = None
            return None
        own = len(words) if lang == "en-IN" else sum(re.search(f"[{SCRIPTS['hi-IN' if lang == 'mr-IN' else lang]}]", w) is not None for w in words)
        if own < 2:                                                     # "okay", "hello", "அலோ", or one word misheard among English ones
            return None
        agrees = hint is None or hint == lang
        long = LONG + 2 if lang == "en-IN" else LONG                    # English words are part of every one of these languages
        if self.leaning == lang or own > 2 and len(words) >= long and agrees and (sure if sure is not None else 0.9) >= SURE:
            return self._to(lang)
        self.leaning = lang
        return None


# Which language to begin with, from the area. The person decides after that.
PLACES = {
    "ta-IN": "chennai|madras|coimbatore|madurai|trichy|tiruchi|salem|erode|vellore|tirunelveli|tamil ?nadu|adyar|velachery|t\\.? ?nagar|tambaram|anna nagar|omr|sholinganallur|pondicherry|puducherry",
    "kn-IN": "bengaluru|bangalore|mysuru|mysore|mangalore|mangaluru|hubli|hubballi|belagavi|belgaum|karnataka|koramangala|indiranagar|whitefield|jayanagar|hsr layout|btm|marathahalli|electronic city|hebbal|yelahanka",
    "ml-IN": "kochi|cochin|ernakulam|thiruvananthapuram|trivandrum|kozhikode|calicut|thrissur|kollam|kannur|kerala|kakkanad|edappally|palakkad|kottayam",
    "te-IN": "hyderabad|secunderabad|vijayawada|visakhapatnam|vizag|guntur|warangal|tirupati|nellore|kurnool|telangana|andhra|ameerpet|kukatpally|gachibowli|madhapur|kondapur|hitech city|miyapur|dilsukhnagar|uppal|begumpet",
    "mr-IN": "mumbai|bombay|pune|nagpur|nashik|nasik|thane|kolhapur|solapur|maharashtra|navi mumbai|andheri|bandra|dadar|borivali|kothrud|hinjewadi|wakad|viman nagar|aurangabad|sambhajinagar",
    "bn-IN": "kolkata|calcutta|howrah|siliguri|durgapur|asansol|west bengal|salt lake|jadavpur|gariahat|ballygunge|behala",
    "gu-IN": "ahmedabad|surat|vadodara|baroda|rajkot|gandhinagar|bhavnagar|jamnagar|gujarat|navrangpura|satellite road|bopal",
    "pa-IN": "ludhiana|amritsar|jalandhar|patiala|mohali|bathinda|punjab",
    "od-IN": "bhubaneswar|bhubaneshwar|cuttack|rourkela|puri|sambalpur|berhampur|odisha|orissa",
}
PLACES = {g: re.compile(rf"\b(?:{names})\b", re.I) for g, names in PLACES.items()}


def likely(area: str) -> str:
    return next((g for g, names in PLACES.items() if names.search(area)), "hi-IN")
