"""Durable dialogue state for chat conversations.

A conversation can be waiting on one thing at a time: a yes/no confirmation
("shall I send this reminder?") or a missing slot ("which invoice?"). The
pending intent is stored in ``chat_sessions.dialogue`` so the next message is
read as the answer instead of starting intent detection over.
"""

import re
from typing import Any

_AFFIRMATIVE = {
    "yes", "y", "yeah", "ok", "okay", "sure", "go", "send", "send it", "do it",
    "haan", "han", "ha", "haanji", "haan ji", "theek", "thik", "theek hai",
    "karo", "bhejo", "bhej do", "approve", "approved", "done",
    "हाँ", "हां", "जी", "ठीक", "ठीक है", "भेजो", "भेज दो", "हो", "करो",
}

_NEGATIVE = {
    "no", "n", "nope", "nah", "cancel", "stop", "don't", "dont", "reject",
    "rejected", "nahi", "na", "mat", "mat bhejo", "cancel karo", "ruko",
    "नहीं", "ना", "मत", "रद्द", "कैंसल", "रोको", "मत भेजो",
}

_CONFIRMATION_CLEAN = re.compile(r"[^0-9A-Za-z\u0900-\u097F\s']")


def parse_confirmation(text: str) -> bool | None:
    """Return True for yes, False for no, None when the message isn't an answer.

    Only short messages count, so a sentence like "I have no idea" never
    cancels a pending action.
    """
    cleaned = _CONFIRMATION_CLEAN.sub(" ", (text or "").casefold())
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return None
    if cleaned in _AFFIRMATIVE:
        return True
    if cleaned in _NEGATIVE:
        return False

    words = set(cleaned.split())
    if len(words) > 3:
        return None
    if words & _AFFIRMATIVE:
        return True
    if words & _NEGATIVE:
        return False
    return None


def pending_from_session(session: dict | None) -> tuple[str | None, dict[str, Any]]:
    dialogue = (session or {}).get("dialogue") or {}
    intent = dialogue.get("pending_intent")
    slots = dialogue.get("pending_slots") or {}
    return intent, slots if isinstance(slots, dict) else {}


def with_pending(intent: str, slots: dict[str, Any] | None = None, last_intent: str | None = None) -> dict:
    """Partial chat_sessions update that arms a follow-up question."""
    dialogue: dict[str, Any] = {"pending_intent": intent, "pending_slots": slots or {}}
    if last_intent:
        dialogue["last_intent"] = last_intent
    return {"dialogue": dialogue}


def clear_pending(last_intent: str | None = None) -> dict:
    """Partial chat_sessions update that resolves the pending question."""
    dialogue: dict[str, Any] = {"pending_intent": None, "pending_slots": {}}
    if last_intent:
        dialogue["last_intent"] = last_intent
    return {"dialogue": dialogue}
