"""TallyPrime setup as a chat conversation, in English, Hinglish, or Hindi.

Owners who only use WhatsApp can enter the same details as Settings ->
TallyPrime. The conversation asks one question at a time, keeps the answers
as a draft, and saves nothing until the user replies SAVE. This module is
pure: the caller loads and stores the session and performs the save.

The English command words (SKIP, CLEAR, CANCEL, SAVE) work in every
language; Hinglish and Hindi equivalents work too. Ledger names, GSTINs and
examples stay as typed, because they must match TallyPrime exactly.
"""

import re
from dataclasses import dataclass, field

from infer.chat_text import translate_cached
from infer.rules.gst_rules import GSTIN_PATTERN
from infer.rules.reply_rules import SUPPORTED_LANGUAGES
from infer.tally.gst import state_name
from infer.tally.mapping import DEFAULTS

MAX_NAME_LENGTH = 100
LANGUAGES = SUPPORTED_LANGUAGES

STEP_FIELDS = (
    "company_name",
    "company_gstin",
    "voucher_type",
    "purchase_ledger",
    "cgst_ledger",
    "sgst_ledger",
    "igst_ledger",
    "round_off_ledger",
    "suppliers",
)
REQUIRED = {"company_gstin"}

# Every user-facing string as (english, hinglish, hindi).
TEXT: dict[str, tuple[str, str, str]] = {
    "intro": (
        (
            "Let's set up TallyPrime here in the chat. I'll ask 9 short questions.\n"
            "Reply SKIP to keep the value shown, CLEAR to remove it, or CANCEL to stop. "
            "Nothing is saved until you confirm at the end."
        ),
        (
            "Chaliye TallyPrime yahin chat mein set up karte hain. Main 9 chhote sawaal poochunga.\n"
            "Dikhayi gayi value rakhne ke liye SKIP, hatane ke liye CLEAR, ya rokne ke liye CANCEL likhiye. "
            "Aakhir mein aapke confirm karne tak kuch save nahi hoga."
        ),
        (
            "चलिए TallyPrime यहीं चैट में सेट करते हैं। मैं 9 छोटे सवाल पूछूँगा।\n"
            "दिखाई गई वैल्यू रखने के लिए SKIP (छोड़ें), हटाने के लिए CLEAR (हटाएं), या रोकने के लिए CANCEL (रद्द) लिखें। "
            "आखिर में आपकी पुष्टि तक कुछ भी सेव नहीं होगा।"
        ),
    ),
    "q.company_name": (
        "What is the company name exactly as it appears in TallyPrime?",
        "TallyPrime mein company ka naam bilkul jaisa likha hai, woh kya hai?",
        "TallyPrime में कंपनी का नाम ठीक वैसा ही क्या है, जैसा वहाँ लिखा है?",
    ),
    "h.company_name": (
        "Leave it unset to import into whichever company is open in TallyPrime.",
        "Khaali chhodenge to voucher TallyPrime mein jo company khuli hai usmein import hoga.",
        "खाली छोड़ने पर वाउचर TallyPrime में खुली हुई कंपनी में इम्पोर्ट होगा।",
    ),
    "q.company_gstin": (
        "What is your company's GSTIN?",
        "Aapki company ka GSTIN kya hai?",
        "आपकी कंपनी का GSTIN क्या है?",
    ),
    "h.company_gstin": (
        "15 characters, e.g. 27AABCD1234E1Z5. Required for export.",
        "15 characters, jaise 27AABCD1234E1Z5. Export ke liye zaroori hai.",
        "15 अक्षर, जैसे 27AABCD1234E1Z5। एक्सपोर्ट के लिए ज़रूरी है।",
    ),
    "q.voucher_type": (
        "Which voucher type should purchase invoices use?",
        "Purchase invoice ke liye kaunsa voucher type use karna hai?",
        "खरीद इनवॉइस के लिए कौन सा वाउचर टाइप इस्तेमाल करना है?",
    ),
    "h.voucher_type": (
        "Most companies use Purchase.",
        "Zyaadatar companies Purchase use karti hain.",
        "ज़्यादातर कंपनियाँ Purchase इस्तेमाल करती हैं।",
    ),
    "q.purchase_ledger": (
        "Which ledger should purchases be posted to?",
        "Purchase kis ledger mein post karni hai?",
        "खरीद किस लेजर में पोस्ट करनी है?",
    ),
    "h.purchase_ledger": (
        "For example Purchase or Purchase Accounts.",
        "Jaise Purchase ya Purchase Accounts.",
        "जैसे Purchase या Purchase Accounts।",
    ),
    "q.cgst_ledger": (
        "What is your CGST ledger name?",
        "Aapke CGST ledger ka naam kya hai?",
        "आपके CGST लेजर का नाम क्या है?",
    ),
    "h.cgst_ledger": (
        "Write {rate} where the rate goes, e.g. CGST {rate}% becomes CGST 9%. A name without {rate} is used for every rate.",
        "Jahan rate aata hai wahan {rate} likhiye, jaise CGST {rate}% se CGST 9% banega. Bina {rate} wala naam har rate ke liye use hoga.",
        "जहाँ दर आती है वहाँ {rate} लिखें, जैसे CGST {rate}% से CGST 9% बनेगा। बिना {rate} वाला नाम हर दर के लिए इस्तेमाल होगा।",
    ),
    "q.sgst_ledger": (
        "What is your SGST ledger name?",
        "Aapke SGST ledger ka naam kya hai?",
        "आपके SGST लेजर का नाम क्या है?",
    ),
    "h.sgst_ledger": (
        "Write {rate} where the rate goes, e.g. SGST {rate}%.",
        "Jahan rate aata hai wahan {rate} likhiye, jaise SGST {rate}%.",
        "जहाँ दर आती है वहाँ {rate} लिखें, जैसे SGST {rate}%।",
    ),
    "q.igst_ledger": (
        "What is your IGST ledger name?",
        "Aapke IGST ledger ka naam kya hai?",
        "आपके IGST लेजर का नाम क्या है?",
    ),
    "h.igst_ledger": (
        "Write {rate} where the rate goes, e.g. IGST {rate}%.",
        "Jahan rate aata hai wahan {rate} likhiye, jaise IGST {rate}%.",
        "जहाँ दर आती है वहाँ {rate} लिखें, जैसे IGST {rate}%।",
    ),
    "q.round_off_ledger": (
        "Which ledger takes round-off differences?",
        "Round-off ka farak kis ledger mein jaana chahiye?",
        "राउंड-ऑफ का अंतर किस लेजर में जाना चाहिए?",
    ),
    "h.round_off_ledger": (
        "For example Round Off.",
        "Jaise Round Off.",
        "जैसे Round Off।",
    ),
    "q.suppliers": (
        "Do any suppliers have a different ledger name in TallyPrime?",
        "Kya kisi supplier ka TallyPrime mein ledger naam alag hai?",
        "क्या किसी सप्लायर का TallyPrime में लेजर नाम अलग है?",
    ),
    "h.suppliers": (
        "Send one per line as Supplier name = Ledger name. Reply SKIP if the ledger names match the invoice.",
        "Har line mein ek bhejiye: Supplier name = Ledger name. Agar ledger naam invoice jaise hi hain to SKIP likhiye.",
        "हर लाइन में एक भेजें: Supplier name = Ledger name। अगर लेजर नाम इनवॉइस जैसे ही हैं तो SKIP लिखें।",
    ),
    "l.company_name": ("Company", "Company", "कंपनी"),
    "l.company_gstin": ("GSTIN", "GSTIN", "GSTIN"),
    "l.voucher_type": ("Voucher type", "Voucher type", "वाउचर टाइप"),
    "l.purchase_ledger": ("Purchase ledger", "Purchase ledger", "खरीद लेजर"),
    "l.cgst_ledger": ("CGST ledger", "CGST ledger", "CGST लेजर"),
    "l.sgst_ledger": ("SGST ledger", "SGST ledger", "SGST लेजर"),
    "l.igst_ledger": ("IGST ledger", "IGST ledger", "IGST लेजर"),
    "l.round_off_ledger": ("Round-off ledger", "Round-off ledger", "राउंड-ऑफ लेजर"),
    "l.suppliers": ("Supplier ledgers", "Supplier ledgers", "सप्लायर लेजर"),
    "current": ("Current", "Abhi", "अभी"),
    "not_set": ("not set", "set nahi hai", "सेट नहीं है"),
    "not_set_required": ("not set (required)", "set nahi hai (zaroori)", "सेट नहीं है (ज़रूरी)"),
    "default": ("default", "default", "डिफ़ॉल्ट"),
    "none": ("none", "koi nahi", "कोई नहीं"),
    "no_changes": ("no changes", "koi badlaav nahi", "कोई बदलाव नहीं"),
    "known_suppliers": (
        "{count} supplier ledger name(s) already saved",
        "{count} supplier ledger naam pehle se saved hain",
        "{count} सप्लायर लेजर नाम पहले से सेव हैं",
    ),
    "gstin_required": (
        "The GSTIN is required before invoices can be exported.",
        "Invoice export karne ke liye GSTIN zaroori hai.",
        "इनवॉइस एक्सपोर्ट करने के लिए GSTIN ज़रूरी है।",
    ),
    "gstin_no_clear": (
        "The GSTIN can't be cleared because exports need it.",
        "GSTIN hataya nahi ja sakta, export ke liye yeh chahiye.",
        "GSTIN हटाया नहीं जा सकता, एक्सपोर्ट के लिए यह ज़रूरी है।",
    ),
    "gstin_invalid": (
        "{answer} is not a valid GSTIN. It should be 15 characters, e.g. 27AABCD1234E1Z5.",
        "{answer} sahi GSTIN nahi hai. Yeh 15 characters ka hona chahiye, jaise 27AABCD1234E1Z5.",
        "{answer} सही GSTIN नहीं है। यह 15 अक्षरों का होना चाहिए, जैसे 27AABCD1234E1Z5।",
    ),
    "gstin_state": (
        "{code} is not a GST state code. Please check the first two digits of the GSTIN.",
        "{code} GST state code nahi hai. GSTIN ke pehle do ank check kijiye.",
        "{code} GST राज्य कोड नहीं है। कृपया GSTIN के पहले दो अंक जाँचें।",
    ),
    "supplier_format": (
        "I couldn't read “{line}”. Use the form Supplier name = Ledger name.",
        "“{line}” samajh nahi aaya. Is tarah likhiye: Supplier name = Ledger name.",
        "“{line}” समझ नहीं आया। इस तरह लिखें: Supplier name = Ledger name।",
    ),
    "supplier_bad": (
        "I couldn't read “{line}”. {error}",
        "“{line}” samajh nahi aaya. {error}",
        "“{line}” समझ नहीं आया। {error}",
    ),
    "supplier_empty": (
        "Send at least one line as Supplier name = Ledger name, or reply SKIP.",
        "Kam se kam ek line bhejiye: Supplier name = Ledger name, ya SKIP likhiye.",
        "कम से कम एक लाइन भेजें: Supplier name = Ledger name, या SKIP लिखें।",
    ),
    "name_empty": ("The name can't be empty.", "Naam khaali nahi ho sakta.", "नाम खाली नहीं हो सकता।"),
    "name_long": (
        "Ledger names must be {max} characters or fewer.",
        "Ledger naam {max} characters se zyada nahi ho sakta.",
        "लेजर नाम {max} अक्षरों से ज़्यादा नहीं हो सकता।",
    ),
    "name_chars": (
        "Names can't contain < or > characters.",
        "Naam mein < ya > nahi ho sakte.",
        "नाम में < या > नहीं हो सकते।",
    ),
    "cancelled": (
        "TallyPrime setup cancelled. Nothing was changed.",
        "TallyPrime setup cancel ho gaya. Kuch nahi badla.",
        "TallyPrime सेटअप रद्द हो गया। कुछ नहीं बदला।",
    ),
    "saved": (
        "TallyPrime details saved. New exports will use:",
        "TallyPrime details save ho gayi. Naye export mein yeh use hoga:",
        "TallyPrime विवरण सेव हो गए। नए एक्सपोर्ट में यह इस्तेमाल होगा:",
    ),
    "suppliers_saved": (
        "{count} supplier ledger name(s) saved.",
        "{count} supplier ledger naam save hue.",
        "{count} सप्लायर लेजर नाम सेव हुए।",
    ),
    "export_hint": (
        "Say “Export to Tally” on an approved invoice to create the voucher.",
        "Voucher banane ke liye approved invoice par “Export to Tally” likhiye.",
        "वाउचर बनाने के लिए स्वीकृत इनवॉइस पर “Export to Tally” लिखें।",
    ),
    "gstin_missing": ("The GSTIN is still missing.", "GSTIN abhi bhi missing hai.", "GSTIN अभी भी नहीं दिया गया है।"),
    "review": (
        "Please check your TallyPrime details:",
        "Apni TallyPrime details check kijiye:",
        "कृपया अपने TallyPrime विवरण जाँचें:",
    ),
    "review_footer": (
        "Reply SAVE to save, a number from 1 to {count} to change that answer, or CANCEL.",
        "Save karne ke liye SAVE, koi jawab badalne ke liye 1 se {count} tak number, ya CANCEL likhiye.",
        "सेव करने के लिए SAVE (हाँ), कोई जवाब बदलने के लिए 1 से {count} तक नंबर, या CANCEL (रद्द) लिखें।",
    ),
    "owner_only": (
        "Only the business owner's WhatsApp number can change TallyPrime settings.",
        "TallyPrime settings sirf business owner ke WhatsApp number se badli ja sakti hain.",
        "TallyPrime सेटिंग्स सिर्फ़ बिज़नेस मालिक के WhatsApp नंबर से बदली जा सकती हैं।",
    ),
    "language_switched": (
        "Okay, I'll continue in English.",
        "Theek hai, ab Hinglish mein baat karte hain.",
        "ठीक है, अब हिंदी में बात करते हैं।",
    ),
}

_START = re.compile(
    r"\b(set\s*up|setup|configure|connect|change|update|edit)\b.*\btally(\s*prime)?\b"
    r"|\btally(\s*prime)?\b.*\b(set\s*up|setup|settings?|details?|config(uration)?|ledgers?|gstin|mapping)\b"
    # Devanagari: no \b, because Python treats vowel signs as non-word characters.
    r"|(टैली|टेली).*(सेटअप|सेट अप|विवरण|जानकारी|सेटिंग|लेजर|लेज़र|GSTIN)"
    r"|(सेटअप|सेट अप|सेट करें|सेट करो).*(टैली|टेली|tally)",
    re.IGNORECASE,
)
_SKIP = {"skip", "next", "same", "keep", "default", "-", "chhodo", "chodo", "aage", "wahi", "rehne do", "छोड़ें", "छोड़ो", "छोड़े", "आगे", "वही"}
_CLEAR = {"clear", "none", "remove", "reset", "hatao", "mitao", "हटाएं", "हटाओ", "हटाएँ"}
_CANCEL = {"cancel", "stop", "exit", "quit", "abort", "band karo", "radd karo", "radd", "रद्द", "रद्द करें", "रद्द करो", "बंद करो"}
_SAVE = {
    "save", "yes", "confirm", "done", "ok", "okay", "y",
    "haan", "haa", "ha", "theek hai", "thik hai", "sahi hai", "save karo",
    "हाँ", "हां", "सेव", "सेव करें", "सेव करो", "ठीक है",
}
_NO_SUPPLIERS = {"no", "nahi", "nahin", "none", "नहीं", "नही"}
_LANGUAGE_COMMANDS = {
    **{language: language for language in LANGUAGES},
    "हिंदी": "hindi",
    "हिन्दी": "hindi",
    "मराठी": "marathi",
    "ગુજરાતી": "gujarati",
    "বাংলা": "bengali",
    "தமிழ்": "tamil",
    "తెలుగు": "telugu",
    "ಕನ್ನಡ": "kannada",
    "മലയാളം": "malayalam",
    "ਪੰਜਾਬੀ": "punjabi",
    "ଓଡ଼ିଆ": "odia",
    "اردو": "urdu",
}
_CONTROL = re.compile(r"[\x00-\x1f\x7f<>]")


def is_setup_request(text: str) -> bool:
    """True for "set up Tally", "tally details", "tally setup karo", "टैली सेटअप", ..."""
    return bool(_START.search(text.casefold()))


def t(language: str, key: str, **values) -> str:
    english, hinglish, hindi = TEXT[key]
    language = (language or "english").lower()
    template = hindi if language == "hindi" else hinglish if language == "hinglish" else english
    text = template.format(**values) if values else template
    if language not in {"english", "hinglish", "hindi"}:
        translated = translate_cached(
            english.format(**values) if values else english, language
        )
        if translated:
            return translated
    return text


@dataclass
class Turn:
    reply: str
    session: dict | None  # None ends the conversation
    save: dict | None = None  # company settings to save
    suppliers: list[dict] = field(default_factory=list)  # supplier ledgers to save
    status: str = "in_progress"  # in_progress | saved | cancelled
    language: str = "english"


def start_setup(
    current: dict,
    suppliers: list[dict],
    language: str = "english",
    *,
    preset: dict | None = None,
    start_step: str | None = None,
) -> Turn:
    language = language if language in LANGUAGES else "english"
    draft = {name: current.get(name) for name in STEP_FIELDS if name != "suppliers"}
    if preset:
        for name in STEP_FIELDS:
            if name != "suppliers" and name in preset and preset[name] is not None:
                draft[name] = preset[name]
    step = start_step if start_step in STEP_FIELDS else STEP_FIELDS[0]
    session = {
        "step": step,
        "draft": draft,
        "suppliers": [],
        "known_suppliers": len(suppliers),
        "editing": False,
        "language": language,
    }
    return Turn(f"{t(language, 'intro')}\n\n{_question(session)}", session, language=language)


def advance_setup(session: dict, text: str) -> Turn:
    language = session.get("language", "english")
    answer = text.strip()
    command = answer.casefold().strip(" .!।")
    if command in _CANCEL:
        return Turn(t(language, "cancelled"), None, status="cancelled", language=language)
    if command in _LANGUAGE_COMMANDS:
        session["language"] = language = _LANGUAGE_COMMANDS[command]
        follow_up = _review(session) if session["step"] == "review" else _question(session)
        return _turn(session, f"{t(language, 'language_switched')}\n\n{follow_up}")
    if session["step"] == "review":
        return _review_answer(session, command)

    if command in {"?", "help", "madad", "मदद"}:
        return _turn(session, _question(session))
    if session["step"] == "suppliers":
        error = _apply_suppliers(session, answer, command)
    else:
        error = _apply_value(session, session["step"], answer, command)
    if error:
        return _turn(session, f"{error}\n\n{_question(session)}")
    return _next(session)


def _turn(session: dict, reply: str) -> Turn:
    return Turn(reply, session, language=session.get("language", "english"))


def _apply_value(session: dict, step: str, answer: str, command: str) -> str | None:
    language = session.get("language", "english")
    draft = session["draft"]
    required = step in REQUIRED
    if command in _SKIP:
        if required and not draft.get(step):
            return t(language, "gstin_required")
        return None
    if command in _CLEAR:
        if required:
            return t(language, "gstin_no_clear")
        draft[step] = None
        return None
    if step == "company_gstin":
        gstin = re.sub(r"\s+", "", answer).upper()
        if not GSTIN_PATTERN.fullmatch(gstin):
            return t(language, "gstin_invalid", answer=answer)
        if state_name(gstin[:2]) is None:
            return t(language, "gstin_state", code=gstin[:2])
        draft[step] = gstin
        return None
    name, error = _clean_name(answer, language)
    if error:
        return error
    draft[step] = name
    return None


def _apply_suppliers(session: dict, answer: str, command: str) -> str | None:
    language = session.get("language", "english")
    if command in _SKIP or command in _NO_SUPPLIERS:
        return None
    if command in _CLEAR:
        session["suppliers"] = []
        return None
    entries = []
    for line in filter(None, (line.strip() for line in answer.splitlines())):
        supplier, separator, ledger = line.partition("=")
        if not separator:
            return t(language, "supplier_format", line=line)
        supplier_name, error = _clean_name(supplier, language)
        ledger_name, ledger_error = _clean_name(ledger, language)
        if error or ledger_error:
            return t(language, "supplier_bad", line=line, error=error or ledger_error)
        entries.append({"supplier_name": supplier_name, "supplier_ledger": ledger_name})
    if not entries:
        return t(language, "supplier_empty")
    merged = {entry["supplier_name"].casefold(): entry for entry in session["suppliers"]}
    merged.update({entry["supplier_name"].casefold(): entry for entry in entries})
    session["suppliers"] = list(merged.values())
    return None


def _clean_name(value: str, language: str) -> tuple[str | None, str | None]:
    name = " ".join(value.split())
    if not name:
        return None, t(language, "name_empty")
    if len(name) > MAX_NAME_LENGTH:
        return None, t(language, "name_long", max=MAX_NAME_LENGTH)
    if _CONTROL.search(name):
        return None, t(language, "name_chars")
    return name, None


def _next(session: dict) -> Turn:
    if session.get("editing"):
        session["editing"] = False
        session["step"] = "review"
        return _turn(session, _review(session))
    index = STEP_FIELDS.index(session["step"])
    if index + 1 < len(STEP_FIELDS):
        session["step"] = STEP_FIELDS[index + 1]
        return _turn(session, _question(session))
    session["step"] = "review"
    return _turn(session, _review(session))


def _review_answer(session: dict, command: str) -> Turn:
    language = session.get("language", "english")
    if command in _SAVE:
        draft = session["draft"]
        if not draft.get("company_gstin"):
            session["step"], session["editing"] = "company_gstin", True
            return _turn(session, f"{t(language, 'gstin_missing')}\n\n{_question(session)}")
        saved = "\n".join(f"• {t(language, 'l.' + name)}: {_shown(name, draft, language)}" for name in STEP_FIELDS if name != "suppliers")
        supplier_note = f"\n• {t(language, 'suppliers_saved', count=len(session['suppliers']))}" if session["suppliers"] else ""
        return Turn(
            f"{t(language, 'saved')}\n{saved}{supplier_note}\n\n{t(language, 'export_hint')}",
            None,
            save=dict(draft),
            suppliers=list(session["suppliers"]),
            status="saved",
            language=language,
        )
    if command.isdigit() and 1 <= int(command) <= len(STEP_FIELDS):
        session["step"], session["editing"] = STEP_FIELDS[int(command) - 1], True
        return _turn(session, _question(session))
    return _turn(session, f"{t(language, 'review_footer', count=len(STEP_FIELDS))}\n\n{_review(session)}")


def _suppliers_text(session: dict) -> str:
    return "; ".join(f"{item['supplier_name']} → {item['supplier_ledger']}" for item in session["suppliers"])


def _question(session: dict) -> str:
    language = session.get("language", "english")
    step = session["step"]
    index = STEP_FIELDS.index(step)
    if step == "suppliers":
        known = session.get("known_suppliers", 0)
        current = _suppliers_text(session) or (t(language, "known_suppliers", count=known) if known else t(language, "none"))
    else:
        current = _shown(step, session["draft"], language)
    return (
        f"{index + 1}/{len(STEP_FIELDS)} {t(language, 'q.' + step)}\n"
        f"{t(language, 'h.' + step)}\n"
        f"{t(language, 'current')}: {current}"
    )


def _review(session: dict) -> str:
    language = session.get("language", "english")
    lines = [t(language, "review")]
    for number, name in enumerate(STEP_FIELDS, start=1):
        if name == "suppliers":
            value = _suppliers_text(session) or t(language, "no_changes")
        else:
            value = _shown(name, session["draft"], language)
        lines.append(f"{number}. {t(language, 'l.' + name)}: {value}")
    lines.append(f"\n{t(language, 'review_footer', count=len(STEP_FIELDS))}")
    return "\n".join(lines)


def _shown(name: str, draft: dict, language: str = "english") -> str:
    value = draft.get(name)
    if value:
        return str(value)
    if name in DEFAULTS:
        return f"{DEFAULTS[name]} ({t(language, 'default')})"
    if name == "company_gstin":
        return t(language, "not_set_required")
    return t(language, "not_set")
