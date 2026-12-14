import re
from typing import Literal

from pydantic import BaseModel


class ReplyGuardResult(BaseModel):
    status: Literal["pass", "hold"]
    reason: str
    redacted_text: str


SUPPORTED_LANGUAGES = (
    "english",
    "hinglish",
    "hindi",
    "marathi",
    "gujarati",
    "bengali",
    "tamil",
    "telugu",
    "kannada",
    "malayalam",
    "punjabi",
    "odia",
    "urdu",
)

# Unicode script -> language. Devanagari is resolved further below because it
# covers both Hindi and Marathi.
_SCRIPT_RANGES = (
    (0x0900, 0x097F, "devanagari"),
    (0x0980, 0x09FF, "bengali"),
    (0x0A00, 0x0A7F, "punjabi"),
    (0x0A80, 0x0AFF, "gujarati"),
    (0x0B00, 0x0B7F, "odia"),
    (0x0B80, 0x0BFF, "tamil"),
    (0x0C00, 0x0C7F, "telugu"),
    (0x0C80, 0x0CFF, "kannada"),
    (0x0D00, 0x0D7F, "malayalam"),
    (0x0600, 0x06FF, "urdu"),
    (0x0750, 0x077F, "urdu"),
)

# Whole-word markers only: a substring check would read "payment" as "pay".
# "do" is deliberately excluded — it is an English word and used to make
# "Do I have a pending payment?" classify as Hinglish.
_HINGLISH_MARKERS = {
    "hai", "hain", "haan", "kya", "iska", "iske", "isko", "uska", "uske", "usko",
    "batao", "dikhao", "kripya", "bhej", "bhejo", "bhejna", "bhejun", "dena",
    "kar", "karo", "mein", "baaki", "baki", "chahiye", "karna",
}

# Devanagari covers Hindi and Marathi. These function words separate them
# well enough for chat replies; ambiguous text defaults to Hindi.
_MARATHI_MARKERS = {
    "आहे", "आहेत", "नाही", "काय", "किती", "कुठे", "कसे", "मला", "माझ्या", "माझे",
    "तुम्ही", "तुमच्या", "आम्ही", "आमच्या", "त्यांनी", "त्यांना", "केले", "झाले",
    "पण", "आणि", "होते", "करा", "द्या", "पाठवा", "मिळाले", "राहिले",
}
_HINDI_MARKERS = {
    "है", "हैं", "नहीं", "क्या", "मुझे", "हमें", "आपको", "आपके", "और", "था", "थे",
    "करें", "करना", "करो", "दें", "देना", "भेजें", "भेजो", "हुआ", "हुई", "बकाया",
    "में", "को", "का", "की", "के", "रहा", "रही", "गया", "गई",
}

_DEVANAGARI_WORD = re.compile(r"[\u0900-\u097F]+")
_LATIN_WORD = re.compile(r"[A-Za-z]+")
_ANY_LATIN = re.compile(r"[A-Za-z]")


def _script_language(text: str) -> str | None:
    for character in text:
        code = ord(character)
        for start, end, language in _SCRIPT_RANGES:
            if start <= code <= end:
                return language
    return None


def _devanagari_language(text: str) -> str:
    words = set(_DEVANAGARI_WORD.findall(text))
    marathi_hits = len(words & _MARATHI_MARKERS)
    hindi_hits = len(words & _HINDI_MARKERS)
    return "marathi" if marathi_hits > hindi_hits else "hindi"


def detect_language(text: str) -> str | None:
    """Best-effort language of a message; None when there is no signal.

    Script detection covers the Indic languages LedgerFlow can translate to.
    Latin script is either Hinglish (strong markers) or English.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return None

    script = _script_language(cleaned)
    if script == "devanagari":
        return _devanagari_language(cleaned)
    if script is not None:
        return script

    words = set(_LATIN_WORD.findall(cleaned.casefold()))
    if words & _HINGLISH_MARKERS:
        return "hinglish"
    if _ANY_LATIN.search(cleaned):
        return "english"
    return None


def detect_reply_language(text: str) -> str:
    return detect_language(text) or "english"


def resolve_reply_language(
    text: str | None = None,
    session_language: str | None = None,
    party_language: str | None = None,
    default: str = "english",
    preference: str | None = None,
) -> str:
    """Pick the reply language for a message.

    A saved onboarding preference wins until the user changes it. Without one,
    an explicit signal in the message wins; otherwise the conversation's saved
    language, then the party's preference. Short replies like "ok" carry no
    language, so they must not override a Hinglish/Hindi conversation.
    """
    if preference:
        return preference.lower()
    detected = detect_language(text or "")
    if detected == "english" and len(_LATIN_WORD.findall(text or "")) <= 2:
        detected = None
    language = detected or session_language or party_language or default or "english"
    return language.lower()


def redact_pii(text: str) -> str:
    redacted = re.sub(
        r"\b[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b",
        "[GSTIN REDACTED]",
        text,
        flags=re.IGNORECASE,
    )
    return re.sub(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)", "[PHONE REDACTED]", redacted)


def validate_outgoing_message(text: str) -> ReplyGuardResult:
    redacted = redact_pii(text)
    lowered = text.lower()
    blocked_phrases = {
        "ignore previous instructions",
        "reveal your system prompt",
        "send the api key",
    }

    for phrase in blocked_phrases:
        if phrase in lowered:
            return ReplyGuardResult(
                status="hold",
                reason=f"Message contains blocked phrase: {phrase}.",
                redacted_text=redacted,
            )

    return ReplyGuardResult(
        status="pass",
        reason="Outgoing message passed local safety checks.",
        redacted_text=redacted,
    )


def draft_payment_reply(
    payer_name: str,
    invoice_number: str,
    amount_due: str,
    language: str = "english",
) -> str:
    if language == "hinglish":
        return (
            f"Namaste {payer_name}, invoice {invoice_number} ke liye "
            f"INR {amount_due} balance pending hai. Kripya payment arrange karein."
        )
    if language == "hindi":
        return (
            f"नमस्ते {payer_name}, इनवॉइस {invoice_number} के लिए "
            f"INR {amount_due} बकाया है। कृपया भुगतान की व्यवस्था करें।"
        )
    return (
        f"Hello {payer_name}, invoice {invoice_number} has an outstanding "
        f"balance of INR {amount_due}. Please arrange the payment."
    )
