from infer import api


def test_invoice_approval_dispatches(monkeypatch):
    calls = {}

    def fake_approve(run_id):
        calls["approve"] = run_id
        return {"run_id": run_id, "status": "posted", "candidate": {"invoice_number": "INV-1"}}

    def fake_reject(run_id):
        calls["reject"] = run_id
        return {"run_id": run_id, "status": "rejected", "candidate": {"invoice_number": "INV-2"}}

    monkeypatch.setattr(api, "approve_fake_invoice", fake_approve)
    monkeypatch.setattr(api, "reject_fake_invoice", fake_reject)

    assert "INV-1" in api.resolve_whatsapp_approval("invoice-abc", "approve")
    assert calls["approve"] == "abc"
    assert "INV-2" in api.resolve_whatsapp_approval("invoice-def", "reject")
    assert calls["reject"] == "def"


def test_reminder_approval_dispatches(monkeypatch):
    calls = {}

    def fake_approve(reminder_id):
        calls["approve"] = reminder_id
        return {"invoice_number": "INV-9", "status": "sent"}

    def fake_reject(reminder_id):
        calls["reject"] = reminder_id
        return {"invoice_number": "INV-9", "status": "rejected"}

    monkeypatch.setattr(api, "approve_reminder", fake_approve)
    monkeypatch.setattr(api, "reject_reminder", fake_reject)

    reply = api.resolve_whatsapp_approval("reminder-42", "approve")
    assert calls["approve"] == 42
    assert "INV-9" in reply
    api.resolve_whatsapp_approval("reminder-43", "reject")
    assert calls["reject"] == 43


def test_unknown_approval_id_is_rejected():
    assert "not supported" in api.resolve_whatsapp_approval("something-else", "approve")
