"""PII detection and redaction.

Deterministic patterns always run. In balanced mode, SIE PII redaction and
GLiNER entity extraction add names/addresses and other spans the regex cannot
see. In strict mode no optional SIE call is made.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

from infer.adapters.sie_client import (
    ENRICHMENT_PROVISION_TIMEOUT_S,
    enrichments_enabled,
    model,
    optional_sie,
)
from infer.config import get_settings

_CACHE: dict[tuple[str, str, str], tuple[PiiEntity, ...]] = {}
_CACHE_LIMIT = 128

_GSTIN = re.compile(r"\b[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", re.IGNORECASE)
_PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)
_IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.IGNORECASE)
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE = re.compile(r"(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{4}[-\s]?\d{5}(?!\d)")
_UTR = re.compile(
    r"\b(?:UTR|UPI|RRN|REF(?:ERENCE)?)[:\s#-]*[A-Z0-9]{8,22}\b", re.IGNORECASE
)
_ACCOUNT = re.compile(r"(?<![\d.])\d{9,18}(?![\d.])")
_AADHAAR = re.compile(r"(?<!\d)\d{4}[-\s]\d{4}[-\s]\d{4}(?!\d)")

_LOCAL_PATTERNS = (
    ("GSTIN", _GSTIN),
    ("PAN", _PAN),
    ("IFSC", _IFSC),
    ("EMAIL", _EMAIL),
    ("PHONE", _PHONE),
    ("UTR", _UTR),
    ("AADHAAR", _AADHAAR),
    ("ACCOUNT", _ACCOUNT),
)

SIE_PII_LABELS = {
    "person": "NAME",
    "name": "NAME",
    "company": "COMPANY",
    "organization": "COMPANY",
    "address": "ADDRESS",
    "location": "ADDRESS",
    "phone": "PHONE",
    "phone number": "PHONE",
    "email": "EMAIL",
    "email address": "EMAIL",
    "account number": "ACCOUNT",
    "bank account": "ACCOUNT",
    "tax id": "TAX_ID",
}

GLINER_LABELS = ["person", "company", "address", "phone", "email", "bank account"]

LABEL_DISPLAY = {
    "ACCOUNT": "ACCOUNT NUMBER",
    "ACCOUNT_NUMBER": "ACCOUNT NUMBER",
    "TAX_ID": "TAX ID",
}

SAFE_PAYLOAD_KEYS = {
    "invoice_number",
    "run_id",
    "amount",
    "total_amount",
    "subtotal",
    "tax_amount",
    "cess_amount",
    "discount_amount",
    "freight_amount",
    "other_charges_amount",
    "quantity",
    "unit_price",
    "tax_rate",
    "confidence",
    "status",
    "event_type",
    "rule_name",
    "score",
    "sha256",
    "hmac",
    "export_id",
    "batch_export_id",
    "payment_id",
    "invoice_id",
    "reminder_id",
    "created_at",
}


@dataclass(frozen=True)
class PiiEntity:
    start: int
    end: int
    label: str
    score: float = 1.0
    source: str = "local"


def _local_entities(text: str) -> list[PiiEntity]:
    entities: list[PiiEntity] = []
    for label, pattern in _LOCAL_PATTERNS:
        for match in pattern.finditer(text):
            entities.append(PiiEntity(match.start(), match.end(), label))
    return entities


def _sie_entities(text: str) -> list[PiiEntity]:
    if get_settings().privacy_mode == "strict" or not enrichments_enabled():
        return []
    if len(text.strip()) < 12 or len(text) > 6000:
        return []

    def pii_request(sie):
        result = sie.extract(
            model("pii"),
            {"text": text},
            provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S,
        )
        return result.get("entities") or []

    def entity_request(sie):
        result = sie.extract(
            model("entities"),
            {"text": text},
            labels=GLINER_LABELS,
            provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S,
        )
        return result.get("entities") or []

    entities: list[PiiEntity] = []
    for raw in optional_sie("PII redaction", pii_request, []):
        try:
            start, end = int(raw["start"]), int(raw["end"])
        except (KeyError, TypeError, ValueError):
            continue
        label = str(raw.get("label", "PII")).lower()
        entities.append(
            PiiEntity(
                start,
                end,
                SIE_PII_LABELS.get(label, label.upper().replace(" ", "_")),
                float(raw.get("score", 0)),
                "sie_pii",
            )
        )
    for raw in optional_sie("PII entities", entity_request, []):
        try:
            start, end = int(raw["start"]), int(raw["end"])
        except (KeyError, TypeError, ValueError):
            continue
        label = SIE_PII_LABELS.get(str(raw.get("label", "")).lower())
        if label is None:
            continue
        entities.append(
            PiiEntity(
                start,
                end,
                label,
                float(raw.get("score", 0)),
                "gliner",
            )
        )
    return entities


def _merge(entities: list[PiiEntity]) -> list[PiiEntity]:
    if not entities:
        return []
    ordered = sorted(entities, key=lambda item: (item.start, -item.end))
    merged: list[PiiEntity] = []
    for entity in ordered:
        if entity.end <= entity.start:
            continue
        if merged and entity.start < merged[-1].end:
            previous = merged[-1]
            merged[-1] = PiiEntity(
                previous.start,
                max(previous.end, entity.end),
                previous.label,
                max(previous.score, entity.score),
                previous.source,
            )
        else:
            merged.append(entity)
    return merged


def detect_entities(text: str, *, use_sie: bool | None = None) -> list[PiiEntity]:
    if not text:
        return []
    settings = get_settings()
    allow_sie = settings.privacy_mode != "strict" if use_sie is None else use_sie
    key = (
        settings.privacy_mode,
        "sie" if allow_sie else "local",
        text,
    )
    cached = _CACHE.get(key)
    if cached is not None:
        return list(cached)
    entities = _local_entities(text)
    if allow_sie:
        entities.extend(_sie_entities(text))
    merged = _merge(entities)
    if len(_CACHE) >= _CACHE_LIMIT:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[key] = tuple(merged)
    return list(merged)


def _replacement(label: str, purpose: str) -> str:
    display = LABEL_DISPLAY.get(label.upper(), label.upper().replace("_", " "))
    if purpose == "log":
        return f"[{display}]"
    if purpose == "model":
        return f"⟦{label.upper()}⟧"
    return f"[{display} REDACTED]"


def redact(text: str, purpose: str = "storage", *, use_sie: bool | None = None) -> str:
    if not text:
        return text
    entities = detect_entities(text, use_sie=use_sie)
    if not entities:
        return text
    redacted = text
    for entity in reversed(entities):
        label = entity.label.upper().replace(" ", "_")
        redacted = (
            redacted[: entity.start]
            + _replacement(label, purpose)
            + redacted[entity.end :]
        )
    return redacted


def redact_payload(value, *, purpose: str = "storage", use_sie: bool = False):
    """Recursively redact strings in an audit payload while keeping amounts."""
    if isinstance(value, str):
        return redact(value, purpose=purpose, use_sie=use_sie)
    if isinstance(value, list):
        return [redact_payload(item, purpose=purpose, use_sie=use_sie) for item in value]
    if isinstance(value, dict):
        return {
            key: (
                item
                if key in SAFE_PAYLOAD_KEYS
                else redact_payload(item, purpose=purpose, use_sie=use_sie)
            )
            for key, item in value.items()
        }
    return value


@lru_cache(maxsize=1)
def privacy_mode() -> str:
    return get_settings().privacy_mode
