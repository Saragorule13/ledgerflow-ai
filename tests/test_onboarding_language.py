from infer import api
from infer.schemas.inbound import InboundMessage

GSTIN = "27AABCU9603R1ZM"


def test_simulator_onboarding_collects_language_first(monkeypatch):
    monkeypatch.setattr(api.settings, "app_env", "local")
    state = {"value": None}
    sessions = []
    parties = []

    def fake_get(conversation_id):
        return state["value"]

    def fake_save(conversation_id, new_state, party_name=None, gstin=None, language=None):
        previous = state["value"] or {}
        state["value"] = {
            "phone_number": conversation_id,
            "state": new_state,
            "party_name": party_name,
            "gstin": gstin,
            "language": language or previous.get("language"),
        }

    monkeypatch.setattr(api, "get_whatsapp_onboarding", fake_get)
    monkeypatch.setattr(api, "save_whatsapp_onboarding", fake_save)
    monkeypatch.setattr(api, "get_chat_session", lambda conversation_id: None)
    monkeypatch.setattr(
        api, "save_chat_session", lambda conversation_id, context: sessions.append(context)
    )
    monkeypatch.setattr(
        api, "register_party_from_chat", lambda *args: parties.append(args)
    )
    monkeypatch.setattr(
        api, "delete_whatsapp_onboarding", lambda conversation_id: state.update(value=None)
    )
    monkeypatch.setattr(api, "handle_tally_setup_text", lambda *args, **kwargs: None)
    monkeypatch.setattr(api, "get_pending_approval_runs", list)

    first = api.simulate_dashboard_chat({"message": "start"})
    assert first["data"]["stage"] == "awaiting_language"
    assert "2. हिंदी" in first["reply"]

    second = api.simulate_dashboard_chat({"message": "2"})
    assert second["language"] == "hindi"
    assert second["data"]["stage"] == "awaiting_business_name"
    assert state["value"]["language"] == "hindi"

    third = api.simulate_dashboard_chat({"message": "Demo Co"})
    assert third["data"]["stage"] == "awaiting_gstin"
    assert "GSTIN" in third["reply"]

    fourth = api.simulate_dashboard_chat({"message": GSTIN})
    assert fourth["data"]["stage"] == "complete"
    assert "Demo Co" in fourth["reply"]
    assert parties[-1] == ("Demo Co", GSTIN, "hindi")
    assert any(context.get("language") == "hindi" for context in sessions)


def test_live_onboarding_saves_language_on_contact(monkeypatch):
    sent = []
    saved_contacts = []
    parties = []
    sessions = []
    state = {
        "value": {
            "phone_number": "919999999999",
            "state": "awaiting_gstin",
            "party_name": "Demo Co",
            "gstin": None,
            "language": "hindi",
        }
    }

    monkeypatch.setattr(api, "get_whatsapp_contact", lambda sender: None)
    monkeypatch.setattr(api, "get_whatsapp_onboarding", lambda sender: state["value"])
    monkeypatch.setattr(api, "save_whatsapp_onboarding", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        api, "delete_whatsapp_onboarding", lambda sender: state.update(value=None)
    )
    monkeypatch.setattr(
        api, "send_whatsapp_text", lambda *args: sent.append(args)
    )
    monkeypatch.setattr(api, "update_whatsapp_message", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        api,
        "save_whatsapp_contact",
        lambda *args, **kwargs: saved_contacts.append((args, kwargs)),
    )
    monkeypatch.setattr(
        api, "register_party_from_chat", lambda *args: parties.append(args)
    )
    monkeypatch.setattr(
        api, "save_chat_session", lambda conversation_id, context: sessions.append(context)
    )

    api.handle_whatsapp_text(
        InboundMessage(
            message_id="m1",
            sender_id="919999999999",
            message_type="text",
            text=GSTIN,
        ),
        {},
    )

    args, kwargs = saved_contacts[-1]
    assert args == ("919999999999", "Demo Co", GSTIN)
    assert kwargs["language"] == "hindi"
    assert parties[-1] == ("Demo Co", GSTIN, "hindi")
    assert any(context.get("language") == "hindi" for context in sessions)
    assert sent
