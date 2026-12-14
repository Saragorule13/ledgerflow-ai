import json
import logging
import re
from typing import Any

from infer.adapters.sie_client import (
    CORE_PROVISION_TIMEOUT_S,
    SIEUnavailableError,
    call_sie,
    enrichments_enabled,
    model,
    sie_configured,
)
from infer.adapters.sie_guard import check_reply_safety
from infer.privacy.tokens import TokenMap

logger = logging.getLogger(__name__)
SIE_RESPONSE_MODEL = model("reply")

RESPONSE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"message": {"type": "string"}},
    "required": ["message"],
}


def _digit_runs(value: Any) -> set[str]:
    """Numbers as bare digit strings, e.g. "11,800.00" -> {"1180000"} and {"11800"}."""
    found: set[str] = set()
    for match in re.findall(r"\d[\d,]*(?:\.\d+)?", json.dumps(value, ensure_ascii=False)):
        plain = match.replace(",", "")
        found.add(plain.replace(".", ""))
        found.add(plain.split(".")[0])
        if plain.endswith(".00"):
            found.add(plain[:-3])
    return found


def numbers_match_facts(message: str, facts: dict[str, Any]) -> bool:
    """Every number the model wrote must come from the verified facts."""
    allowed = _digit_runs(facts)
    for match in re.findall(r"\d[\d,]*(?:\.\d+)?", message):
        plain = match.replace(",", "")
        candidates = {plain.replace(".", ""), plain.split(".")[0]}
        if not candidates & allowed:
            return False
    return True


def generate_invoice_reply(
    facts: dict[str, Any],
    language: str,
    fallback: str,
) -> str:
    """Phrase verified facts naturally without allowing the model to calculate them.

    The deterministic ``fallback`` is used when SIE is unavailable, when the
    reply contains a number that is not in ``facts``, or when the guardrail
    model flags the reply as unsafe.
    """
    if not sie_configured() or not enrichments_enabled():
        return fallback

    token_map = TokenMap()
    safe_facts = token_map.tokenize(json.dumps(facts, ensure_ascii=False))
    prompt = (
        "You are LedgerFlow, a concise WhatsApp accounting assistant. "
        "Write one natural reply using only the verified facts below. "
        "Do not change, calculate, or invent any number. "
        "Use INR currency. Keep it under 350 characters. "
        "Sound warm and conversational, not robotic. State the result first and give one clear next action when appropriate. "
        "Do not use generic phrases such as 'I understand' when you can answer directly. "
        f"Preferred language: {language}. Hinglish means conversational Hindi written in Latin script, not formal Hindi transliteration.\n\n"
        f"Verified facts:\n{safe_facts}"
    )
    try:
        result = call_sie(
            "reply generation",
            lambda sie: sie.chat_completions(
                SIE_RESPONSE_MODEL,
                [{"role": "user", "content": prompt}],
                max_completion_tokens=180,
                extra_body={"temperature": 0.2, "presence_penalty": 0},
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "ledgerflow_reply",
                        "strict": True,
                        "schema": RESPONSE_SCHEMA,
                    },
                },
                provision_timeout_s=CORE_PROVISION_TIMEOUT_S,
            ),
        )
        content = result["choices"][0]["message"]["content"]
        message = json.loads(content).get("message", "").strip()
    except (SIEUnavailableError, KeyError, IndexError, TypeError, ValueError) as error:
        logger.warning("SIE reply generation failed; using deterministic reply: %s", error)
        return fallback

    if not message or len(message) > 350:
        return fallback
    if not token_map.all_tokens_present(message):
        logger.warning("SIE reply dropped a privacy placeholder; using deterministic reply.")
        return fallback
    message = token_map.restore(message)
    if not numbers_match_facts(message, facts):
        logger.warning("SIE reply contained a number not in the facts; using deterministic reply.")
        return fallback
    if not check_reply_safety(message).safe:
        logger.warning("SIE guardrail flagged a generated reply; using deterministic reply.")
        return fallback
    return message
