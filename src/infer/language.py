"""Explicit "reply in <language>" chat commands.

Kept separate from ``detect_reply_language``: "hindi" is a command, while the
same word inside a sentence says nothing about the language being used.
"""

import re

_LANGUAGE_NAMES = {
    "english": "english",
    "hinglish": "hinglish",
    "hindi": "hindi",
    "marathi": "marathi",
    "gujarati": "gujarati",
    "bengali": "bengali",
    "tamil": "tamil",
    "telugu": "telugu",
    "kannada": "kannada",
    "malayalam": "malayalam",
    "punjabi": "punjabi",
    "odia": "odia",
    "urdu": "urdu",
    # Native names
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

# Words that turn a bare language name into a switch request.
_SWITCH_WORDS = {
    "in", "into", "to", "mein", "me", "bolo", "bol", "baat", "karo", "kar",
    "reply", "switch", "talk", "speak", "please", "jawab",
    "में", "मे", "बोलो", "बोल", "बात", "करो", "जवाब", "उत्तर",
}

LANGUAGE_LABELS = {
    "english": "English",
    "hinglish": "Hinglish",
    "hindi": "Hindi",
    "marathi": "Marathi",
    "gujarati": "Gujarati",
    "bengali": "Bengali",
    "tamil": "Tamil",
    "telugu": "Telugu",
    "kannada": "Kannada",
    "malayalam": "Malayalam",
    "punjabi": "Punjabi",
    "odia": "Odia",
    "urdu": "Urdu",
}

_CLEAN = re.compile(r"[^\w\u0900-\u097F\s']")

# Ordered onboarding choices. Labels are shown in their own script so the menu
# is usable before a preference exists.
LANGUAGE_OPTIONS = (
    ("english", "English"),
    ("hindi", "हिंदी"),
    ("hinglish", "Hinglish"),
    ("marathi", "मराठी"),
    ("gujarati", "ગુજરાતી"),
    ("bengali", "বাংলা"),
    ("tamil", "தமிழ்"),
    ("telugu", "తెలుగు"),
    ("kannada", "ಕನ್ನಡ"),
    ("malayalam", "മലയാളം"),
    ("punjabi", "ਪੰਜਾਬੀ"),
    ("odia", "ଓଡ଼ିଆ"),
    ("urdu", "اردو"),
)

_MENU_REQUESTS = {
    "language", "languages", "lang", "bhasha", "भाषा",
    "change language", "choose language", "language change",
    "language change karo", "bhasha change", "bhasha badlo",
    "भाषा बदलो", "भाषा चुनो", "भाषा चुनें",
}

_NUMBER_OPTION = re.compile(r"^(?:option\s*)?(\d{1,2})\b")


def language_menu() -> str:
    lines = "\n".join(
        f"{index}. {label}" for index, (_, label) in enumerate(LANGUAGE_OPTIONS, 1)
    )
    return (
        "Choose your language / भाषा चुनें:\n"
        f"{lines}\n\n"
        "Reply with a number or the language name."
    )


def parse_language_option(text: str) -> str | None:
    """Parse an onboarding menu answer: "2", "option 4", "Hindi", "मराठी", "skip"."""
    cleaned = " ".join(_CLEAN.sub(" ", (text or "").casefold()).split())
    if not cleaned:
        return None
    if cleaned in {"skip", "default"}:
        return "english"

    match = _NUMBER_OPTION.match(cleaned)
    if match:
        index = int(match.group(1))
        if 1 <= index <= len(LANGUAGE_OPTIONS):
            return LANGUAGE_OPTIONS[index - 1][0]
        return None

    if cleaned in _LANGUAGE_NAMES:
        return _LANGUAGE_NAMES[cleaned]

    words = cleaned.split()
    if len(words) <= 3:
        for name, language in _LANGUAGE_NAMES.items():
            if name == cleaned or (" " not in name and name in words):
                return language
    return None


def is_language_menu_request(text: str) -> bool:
    cleaned = " ".join(_CLEAN.sub(" ", (text or "").casefold()).split())
    return cleaned in _MENU_REQUESTS



def parse_language_command(text: str) -> str | None:
    """Return the requested language for "hindi", "in hindi", "मराठी में बोलो"."""
    cleaned = " ".join(_CLEAN.sub(" ", (text or "").casefold()).split())
    if not cleaned:
        return None
    if cleaned in _LANGUAGE_NAMES:
        return _LANGUAGE_NAMES[cleaned]

    words = cleaned.split()
    if len(words) > 5:
        return None
    found: str | None = None
    for name, language in _LANGUAGE_NAMES.items():
        if " " in name:
            if name in cleaned:
                found = language
        elif name in words:
            found = language
    if found is None:
        return None
    return found if any(word in _SWITCH_WORDS for word in words) else None
