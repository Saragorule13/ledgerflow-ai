from infer.dialogue import (
    clear_pending,
    parse_confirmation,
    pending_from_session,
    with_pending,
)


def test_parses_yes_in_english_hinglish_and_hindi():
    for text in ("yes", "ok", "sure", "haan", "haanji", "bhejo", "हाँ", "जी", "ठीक है"):
        assert parse_confirmation(text) is True


def test_parses_no_in_english_hinglish_and_hindi():
    for text in ("no", "nope", "cancel", "nahi", "mat bhejo", "नहीं", "रद्द"):
        assert parse_confirmation(text) is False


def test_ignores_messages_that_are_not_answers():
    assert parse_confirmation("what is pending?") is None
    assert parse_confirmation("I have no idea what this is") is None
    assert parse_confirmation("") is None
    assert parse_confirmation("show sharma ka payment status") is None


def test_pending_round_trip():
    update = with_pending("send_reminder", {"reminder_id": 7}, last_intent="payment_reminder")

    assert update["dialogue"]["pending_intent"] == "send_reminder"
    assert update["dialogue"]["pending_slots"] == {"reminder_id": 7}
    assert update["dialogue"]["last_intent"] == "payment_reminder"
    assert pending_from_session({"dialogue": update["dialogue"]}) == (
        "send_reminder",
        {"reminder_id": 7},
    )


def test_clear_pending_and_empty_session():
    cleared = clear_pending()
    assert cleared["dialogue"]["pending_intent"] is None
    assert cleared["dialogue"]["pending_slots"] == {}
    assert pending_from_session(None) == (None, {})
    assert pending_from_session({}) == (None, {})
