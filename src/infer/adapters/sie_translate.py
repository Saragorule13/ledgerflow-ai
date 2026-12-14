"""Machine translation with MADLAD-400 (SIE "Translation").

Translates already-verified English text. The translation is rejected, and
``None`` returned, if it adds a number or drops an amount, so a reminder can
never show a different balance from the ledger.
"""

import re
import unicodedata

from infer.adapters.sie_client import (
    ENRICHMENT_PROVISION_TIMEOUT_S,
    model,
    optional_sie,
)
from infer.privacy.tokens import TokenMap

# LedgerFlow language name -> MADLAD-400 target tag.
LANGUAGE_CODES = {
    "hindi": "hi",
    "marathi": "mr",
    "gujarati": "gu",
    "bengali": "bn",
    "tamil": "ta",
    "telugu": "te",
    "kannada": "kn",
    "malayalam": "ml",
    "punjabi": "pa",
    "odia": "or",
    "urdu": "ur",
}

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _ascii_digits(text: str) -> str:
    """Map Devanagari, Gujarati, and other Unicode digits to 0-9."""
    return "".join(str(unicodedata.digit(character)) if character.isdigit() else character for character in text)


def _numbers(text: str) -> set[str]:
    values = set()
    for match in _NUMBER.findall(_ascii_digits(text)):
        plain = match.replace(",", "")
        values.add(plain.removesuffix(".00"))
    return values


def numbers_preserved(source: str, translated: str) -> bool:
    return _numbers(translated) == _numbers(source)


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def translate(text: str, language: str) -> str | None:
    code = LANGUAGE_CODES.get(language.lower())
    if code is None or not text.strip():
        return None

    original = text
    token_map = TokenMap()
    text = token_map.tokenize(text)
    # MADLAD tends to drop later sentences of a multi-sentence input, so
    # translate one sentence at a time.
    sentences = [part for part in _SENTENCE_END.split(text.strip()) if part]

    def request(sie):
        parts = []
        for sentence in sentences:
            result = sie.generate(
                model("translate"),
                f"<2{code}> {sentence}",
                max_new_tokens=160,
                temperature=0,
                provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S,
            )
            parts.append((result.get("text") or "").strip())
        return " ".join(part for part in parts if part)

    translated = optional_sie("translation", request, "")
    if not translated or not token_map.all_tokens_present(translated):
        return None
    restored = token_map.restore(translated)
    if not numbers_preserved(original, restored):
        return None
    return restored
