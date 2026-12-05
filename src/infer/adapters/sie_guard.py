"""Guardrails with Qwen3Guard.

The guard model answers in a fixed format such as
"Safety: Unsafe\nCategories: PII". Only "Unsafe" blocks; "Controversial" is
logged and allowed, because finance replies rarely need that strictness.
When SIE is unavailable the check is skipped (``checked=False``) and the
local phrase check in ``rules/reply_rules.py`` still applies at send time.
"""

import logging
import re
from dataclasses import dataclass, field

from infer.adapters.sie_client import (
    ENRICHMENT_PROVISION_TIMEOUT_S,
    model,
    optional_sie,
)

logger = logging.getLogger(__name__)

_VERDICT = re.compile(r"Safety:\s*(Safe|Unsafe|Controversial)", re.IGNORECASE)
_CATEGORIES = re.compile(r"Categories:\s*([^\n]+)", re.IGNORECASE)


@dataclass(frozen=True)
class GuardResult:
    safe: bool
    checked: bool
    verdict: str = "unchecked"
    categories: list[str] = field(default_factory=list)


def parse_guard_output(content: str) -> GuardResult:
    verdict_match = _VERDICT.search(content or "")
    if verdict_match is None:
        return GuardResult(safe=True, checked=False)
    verdict = verdict_match.group(1).capitalize()
    categories_match = _CATEGORIES.search(content)
    categories = [
        item.strip()
        for item in (categories_match.group(1).split(",") if categories_match else [])
        if item.strip() and item.strip().lower() != "none"
    ]
    if verdict == "Controversial":
        logger.info("Guardrail marked text controversial: %s", categories)
    return GuardResult(safe=verdict != "Unsafe", checked=True, verdict=verdict, categories=categories)


def _guard(messages: list[dict]) -> GuardResult:
    unchecked = GuardResult(safe=True, checked=False)

    def request(sie):
        result = sie.chat_completions(
            model("guard"),
            messages,
            max_completion_tokens=40,
            provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S,
        )
        return parse_guard_output(result["choices"][0]["message"]["content"])

    return optional_sie("guardrail check", request, unchecked)


def check_reply_safety(reply: str) -> GuardResult:
    """Moderate a reply LedgerFlow is about to send."""
    return _guard(
        [
            {"role": "user", "content": "Write a WhatsApp reply to a vendor about their invoice or payment."},
            {"role": "assistant", "content": reply},
        ]
    )


def check_inbound_safety(text: str) -> GuardResult:
    """Screen user text (e.g. a voice transcript) before it reaches a model prompt."""
    return _guard([{"role": "user", "content": text}])
