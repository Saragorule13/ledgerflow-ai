"""PII redaction (SIE "Redact (PII)").

Applied to free text that goes into the permanent audit trail, such as an
operator's override reason. Falls back to the local GSTIN and phone regex
when SIE is unavailable, so text is never stored unredacted because of an
outage.
"""

import re

from infer.adapters.sie_client import (
    ENRICHMENT_PROVISION_TIMEOUT_S,
    model,
    optional_sie,
)
from infer.rules.reply_rules import redact_pii

MIN_SCORE = 0.5
_ACCOUNT_NUMBER = re.compile(r"(?<!\d)\d{9,18}(?!\d)")


def redact_text(text: str) -> str:
    if not text.strip():
        return text

    def request(sie):
        result = sie.extract(model("pii"), {"text": text}, provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S)
        return result.get("entities") or []

    entities = [
        entity
        for entity in optional_sie("PII redaction", request, [])
        if float(entity.get("score", 0)) >= MIN_SCORE and entity.get("start") is not None and entity.get("end") is not None
    ]

    # Merge overlapping spans (the model can return "account 1234" and "1234").
    spans: list[tuple[int, int, str]] = []
    for entity in sorted(entities, key=lambda item: (item["start"], -item["end"])):
        start, end, label = int(entity["start"]), int(entity["end"]), str(entity.get("label", "pii"))
        if spans and start < spans[-1][1]:
            previous = spans[-1]
            spans[-1] = (previous[0], max(previous[1], end), previous[2])
        else:
            spans.append((start, end, label))

    redacted = text
    for start, end, label in reversed(spans):
        redacted = f"{redacted[:start]}[{label.upper()} REDACTED]{redacted[end:]}"
    # Always apply the local patterns too: GSTINs and phone numbers, plus long
    # digit runs (bank account numbers), which the model can miss.
    redacted = redact_pii(redacted)
    return _ACCOUNT_NUMBER.sub("[ACCOUNT NUMBER REDACTED]", redacted)
