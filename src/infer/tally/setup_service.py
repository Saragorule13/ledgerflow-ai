"""Runs the TallyPrime chat setup against the database.

Used by the WhatsApp Simulator and by the live WhatsApp text handler.
"""

from infer.database import (
    delete_tally_setup_session,
    get_tally_settings,
    get_tally_setup_session,
    list_tally_supplier_ledgers,
    save_tally_setup,
    save_tally_setup_session,
)
from infer.rules.reply_rules import detect_reply_language
from infer.tally.mapping import supplier_key
from infer.tally.setup_chat import (
    LANGUAGES,
    advance_setup,
    is_setup_request,
    start_setup,
)


def setup_language(text: str, language_hint: str | None) -> str:
    """Language for a new setup: the request's own language, else the conversation's."""
    detected = detect_reply_language(text)
    if detected == "english" and language_hint in LANGUAGES:
        return language_hint
    return detected


def _result(turn) -> dict:
    return {
        "reply": turn.reply,
        "intent": "tally_setup",
        "language": turn.language,
        "data": {
            "status": turn.status,
            "active": turn.session is not None,
            "step": turn.session["step"] if turn.session else None,
        },
    }


def handle_tally_setup_text(conversation_id: str, text: str, actor: str, language_hint: str | None = None) -> dict | None:
    """Reply to a chat message if it starts or continues TallyPrime setup, else None.

    The language is fixed when setup starts (answers like "Demo Co" carry no
    language) and changes only when the user replies ENGLISH, HINGLISH, or HINDI.
    """
    session = get_tally_setup_session(conversation_id)
    if session is None:
        if not is_setup_request(text):
            return None
        turn = start_setup(get_tally_settings(), list_tally_supplier_ledgers(), setup_language(text, language_hint))
    else:
        turn = advance_setup(session, text)

    if turn.save is not None:
        suppliers = [item | {"supplier_key": supplier_key(item["supplier_name"])} for item in turn.suppliers]
        save_tally_setup(turn.save, suppliers, actor, conversation_id)
    elif turn.session is None:
        delete_tally_setup_session(conversation_id)
    else:
        save_tally_setup_session(conversation_id, turn.session)

    return _result(turn)


def begin_tally_setup(
    conversation_id: str,
    actor: str,
    language: str,
    *,
    preset: dict | None = None,
    start_step: str | None = None,
) -> dict:
    """Start Tally setup directly (used by onboarding) without a setup command."""
    turn = start_setup(
        get_tally_settings(),
        list_tally_supplier_ledgers(),
        language,
        preset=preset,
        start_step=start_step,
    )
    if turn.session is not None:
        save_tally_setup_session(conversation_id, turn.session)
    return _result(turn)
