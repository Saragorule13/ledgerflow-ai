from infer import api


def test_pending_reminder_confirmation_approves(monkeypatch):
    saved = []
    monkeypatch.setattr(api, "save_chat_session", lambda cid, ctx: saved.append(ctx))
    monkeypatch.setattr(
        api, "approve_reminder", lambda reminder_id: {"invoice_number": "INV-1", "status": "sent"}
    )
    session = {
        "dialogue": {"pending_intent": "send_reminder", "pending_slots": {"reminder_id": 7}}
    }

    reply = api._answer_pending_dialogue("chat:1", session, "haan", "hinglish")

    assert "INV-1" in reply
    assert saved[-1]["dialogue"]["pending_intent"] is None


def test_pending_reminder_confirmation_rejects(monkeypatch):
    monkeypatch.setattr(api, "save_chat_session", lambda *args: None)
    monkeypatch.setattr(
        api, "reject_reminder", lambda reminder_id: {"invoice_number": "INV-2"}
    )
    session = {
        "dialogue": {"pending_intent": "send_reminder", "pending_slots": {"reminder_id": 8}}
    }

    assert "INV-2" in api._answer_pending_dialogue("chat:1", session, "nahi", "hinglish")


def test_pending_supplier_lookup_resolves(monkeypatch):
    monkeypatch.setattr(api, "save_chat_session", lambda *args: None)
    monkeypatch.setattr(
        api,
        "resolve_supplier_context",
        lambda text: {"supplier_name": "Sharma Traders & Co.", "invoices": []},
    )
    monkeypatch.setattr(
        api, "answer_supplier_context", lambda context, language: ("Resolved Sharma", {})
    )
    session = {"dialogue": {"pending_intent": "supplier_lookup", "pending_slots": {}}}

    assert api._answer_pending_dialogue("chat:1", session, "Traders", "english") == "Resolved Sharma"


def test_pending_payment_reminder_clears_without_invoice_number(monkeypatch):
    saved = []
    monkeypatch.setattr(api, "save_chat_session", lambda cid, ctx: saved.append(ctx))
    session = {"dialogue": {"pending_intent": "payment_reminder", "pending_slots": {}}}

    assert api._answer_pending_dialogue("chat:1", session, "hello", "english") is None
    assert saved[-1]["dialogue"]["pending_intent"] is None


def test_remember_reminder_pending_stores_draft(monkeypatch):
    saved = []
    monkeypatch.setattr(api, "save_chat_session", lambda cid, ctx: saved.append(ctx))

    api._remember_reminder_pending(
        "chat:1", {"status": "draft_created", "reminder": {"reminder_id": 5}}
    )

    assert saved[-1]["dialogue"]["pending_intent"] == "send_reminder"
    assert saved[-1]["dialogue"]["pending_slots"] == {"reminder_id": 5}


def test_remember_reminder_pending_asks_for_invoice(monkeypatch):
    saved = []
    monkeypatch.setattr(api, "save_chat_session", lambda cid, ctx: saved.append(ctx))

    api._remember_reminder_pending("chat:1", {"status": "no_invoice"})

    assert saved[-1]["dialogue"]["pending_intent"] == "payment_reminder"
