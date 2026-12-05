"""Named-entity extraction with GLiNER2 (SIE "Named Entities").

Used on bank and UPI narrations, where invoice references appear in forms
the regex misses, such as "against bill 7781" or "invoice 1042 ke liye".
"""

import re

from infer.adapters.sie_client import (
    ENRICHMENT_PROVISION_TIMEOUT_S,
    model,
    optional_sie,
)

REFERENCE_LABELS = ["invoice number", "bill number"]
MIN_SCORE = 0.6


def invoice_references(text: str) -> set[str]:
    """Possible invoice references in free text, upper-cased. Empty when SIE is unavailable."""
    if not text.strip():
        return set()

    def request(sie):
        result = sie.extract(
            model("entities"),
            {"text": text},
            labels=REFERENCE_LABELS,
            provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S,
        )
        return result.get("entities") or []

    references: set[str] = set()
    for entity in optional_sie("narration entities", request, []):
        if entity.get("label") not in REFERENCE_LABELS or float(entity.get("score", 0)) < MIN_SCORE:
            continue
        # Drop a leading "bill", "invoice no." etc., but keep prefixes that are
        # part of the number itself, such as "INV-1042".
        value = re.sub(
            r"^(?:invoice|inv|bill)\b(?![-/])\.?\s*(?:no\.?|number|#)?\s*",
            "",
            entity.get("text", ""),
            flags=re.IGNORECASE,
        )
        value = value.strip(" .,:;#").upper()
        if any(character.isdigit() for character in value):
            references.add(value)
    return references
