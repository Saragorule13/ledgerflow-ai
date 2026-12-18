from infer import api
from infer.config import get_settings
from infer.schemas.inbound import InboundMessage


def test_waha_approval_polls_only_enabled_in_demo_environment(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "whatsapp_provider", "waha")
    monkeypatch.setattr(settings, "waha_demo_polls", True)
    monkeypatch.setattr(settings, "whatsapp_send_enabled", True)
    monkeypatch.setattr(settings, "app_env", "local")
    assert api._waha_demo_polls_enabled() is True

    monkeypatch.setattr(settings, "app_env", "production")
    assert api._waha_demo_polls_enabled() is False

    monkeypatch.setattr(settings, "app_env", "local")
    monkeypatch.setattr(settings, "waha_demo_polls", False)
    assert api._waha_demo_polls_enabled() is False


def test_waha_poll_vote_approves_saved_invoice_and_clears_poll(monkeypatch):
    saved = []
    sent = []
    approval_calls = []
    monkeypatch.setattr(
        api,
        "get_chat_session",
        lambda conversation_id: {
            "language": "english",
            "dialogue": {
                "waha_approval_poll_id": "POLL-1",
                "waha_approval_id": "invoice-run-1",
            },
        },
    )
    monkeypatch.setattr(api, "get_whatsapp_contact", lambda sender: {"language": "english"})
    monkeypatch.setattr(api, "is_whatsapp_owner", lambda sender: True)
    monkeypatch.setattr(
        api,
        "resolve_whatsapp_approval",
        lambda approval_id, decision, language: approval_calls.append((approval_id, decision))
        or "Invoice approved.",
    )
    monkeypatch.setattr(
        api,
        "save_chat_session",
        lambda conversation_id, context: saved.append((conversation_id, context)),
    )
    monkeypatch.setattr(api, "update_whatsapp_message", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        api,
        "safe_send_whatsapp_text",
        lambda *args: sent.append(args),
    )

    api._handle_waha_poll_vote(
        InboundMessage(
            message_id="VOTE-1",
            sender_id="168547703603309",
            message_type="text",
            text="Approve invoice",
            poll_id="POLL-1",
            poll_options=["Approve invoice"],
        ),
        {},
    )

    assert approval_calls == [("invoice-run-1", "approve")]
    assert sent and sent[0][1] == "Invoice approved."
    assert saved
    assert saved[-1][1]["dialogue"]["waha_approval_poll_id"] == ""
    assert saved[-1][1]["dialogue"]["waha_approval_id"] == ""


def test_waha_poll_vote_rejects_non_owner(monkeypatch):
    sent = []
    monkeypatch.setattr(
        api,
        "get_chat_session",
        lambda conversation_id: {
            "language": "english",
            "dialogue": {
                "waha_approval_poll_id": "POLL-1",
                "waha_approval_id": "invoice-run-1",
            },
        },
    )
    monkeypatch.setattr(api, "get_whatsapp_contact", lambda sender: {"language": "english"})
    monkeypatch.setattr(api, "is_whatsapp_owner", lambda sender: False)
    monkeypatch.setattr(api, "update_whatsapp_message", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        api,
        "safe_send_whatsapp_text",
        lambda *args: sent.append(args),
    )

    api._handle_waha_poll_vote(
        InboundMessage(
            message_id="VOTE-2",
            sender_id="919511731596",
            message_type="text",
            text="Approve invoice",
            poll_id="POLL-1",
            poll_options=["Approve invoice"],
        ),
        {},
    )

    assert sent and "account owner" in sent[0][1]
