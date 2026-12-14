"""Outbound data-loss prevention.

A vendor may see their own invoice, amount, phone, GSTIN, and email. They must
not see another party's identifiers. The screen is local-only so sending never
waits on a model; owner sends are allowed through.
"""

from dataclasses import dataclass, field

from infer.privacy.pii import PiiEntity, detect_entities


@dataclass(frozen=True)
class OutboundScreen:
    safe: bool
    redacted: str
    categories: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def _normal(value: str | None) -> str:
    return "".join(character for character in (value or "") if character.isalnum()).casefold()


def screen_outbound(
    text: str,
    *,
    recipient: str,
    allowed_values: set[str] | None = None,
    forbidden_values: set[str] | None = None,
    owner: bool = False,
) -> OutboundScreen:
    if not text or owner:
        return OutboundScreen(True, text)

    allowed = {_normal(value) for value in (allowed_values or set()) if value}
    allowed.add(_normal(recipient))
    forbidden = {_normal(value) for value in (forbidden_values or set()) if value}
    entities: list[PiiEntity] = detect_entities(text, use_sie=False)
    reasons: list[str] = []
    categories: list[str] = []
    redacted = text

    replacements: list[tuple[int, int, str]] = []
    for entity in entities:
        original = text[entity.start : entity.end]
        normalized = _normal(original)
        if not normalized or normalized in allowed:
            continue
        if any(
            normalized == item
            or (len(item) >= 6 and item in normalized)
            or (len(normalized) >= 6 and normalized in item)
            for item in allowed
        ):
            continue
        if normalized in forbidden or any(item and item in normalized for item in forbidden):
            reasons.append("other-party identifier")
        else:
            reasons.append(entity.label.lower())
        categories.append(entity.label)
        replacements.append(
            (entity.start, entity.end, f"[{entity.label.upper()} REDACTED]")
        )

    for start, end, replacement in sorted(replacements, reverse=True):
        redacted = redacted[:start] + replacement + redacted[end:]
    return OutboundScreen(
        safe=not reasons,
        redacted=redacted,
        categories=sorted(set(categories)),
        reasons=sorted(set(reasons)),
    )
