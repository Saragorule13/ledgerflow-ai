from infer import api


def test_explain_prefers_recent_rejected_run(monkeypatch):
    posted = {
        "run_id": "run-posted",
        "status": "posted",
        "candidate": {"invoice_number": "WOE-902", "supplier_name": "WillowBrook"},
        "rule_results": [],
    }
    rejected = {
        "run_id": "run-rejected",
        "status": "rejected",
        "candidate": {"invoice_number": "WOE-901", "supplier_name": "WillowBrook"},
        "rule_results": [],
        "audit_events": [
            {"event_type": "invoice_rejected", "payload": {"reason": "operator_rejected"}}
        ],
        "created_at": "2026-12-13T10:00:00+00:00",
    }

    def fake_detail(run_id):
        return {"run-posted": posted, "run-rejected": rejected}.get(run_id)

    monkeypatch.setattr(api, "get_approval_run_detail", fake_detail)
    monkeypatch.setattr(
        api,
        "list_approval_runs",
        lambda status=None, limit=5: [rejected] if status == "rejected" else [],
    )

    reply, data = api.answer_chat_intent(
        "explain_invoice", {"run_id": "run-posted"}, "english"
    )

    assert data["run_id"] == "run-rejected"
    assert "operator" in reply.lower()
