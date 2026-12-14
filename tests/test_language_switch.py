from infer import api


def test_simulator_switches_language_and_persists(monkeypatch):
    monkeypatch.setattr(api.settings, "app_env", "local")
    saved = []
    monkeypatch.setattr(api, "get_chat_session", lambda conversation_id: None)
    monkeypatch.setattr(
        api, "save_chat_session", lambda conversation_id, context: saved.append(context)
    )
    monkeypatch.setattr(api, "get_whatsapp_onboarding", lambda conversation_id: None)
    monkeypatch.setattr(api, "handle_tally_setup_text", lambda *args, **kwargs: None)
    monkeypatch.setattr(api, "get_pending_approval_runs", list)
    monkeypatch.setattr(api, "resolve_supplier_context", lambda text: None)

    result = api.simulate_dashboard_chat({"message": "hindi"})

    assert result["language"] == "hindi"
    assert result["intent"] == "language"
    assert "Hindi" in result["reply"]
    assert saved[-1]["language"] == "hindi"
