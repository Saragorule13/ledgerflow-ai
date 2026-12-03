from infer import api


def test_unified_approval_queue_combines_invoices_and_reminders(monkeypatch):
    monkeypatch.setattr(
        api,
        "get_pending_approval_runs",
        lambda: [
            {
                "run_id": "invoice-run-1",
                "status": "needs_approval",
                "candidate": {"invoice_number": "INV-001"},
            }
        ],
    )
    monkeypatch.setattr(
        api,
        "get_pending_reminder_drafts",
        lambda: [
            {
                "reminder_id": 7,
                "payment_id": 3,
                "invoice_number": "INV-002",
                "message": "Please pay the remaining balance.",
                "status": "needs_approval",
                "created_at": "2026-12-03T10:00:00+00:00",
                "next_action": "/reminders/7/approve",
            }
        ],
    )

    result = api.list_pending_approvals()

    assert [item["kind"] for item in result["approvals"]] == [
        "invoice",
        "payment_reminder",
    ]
    assert result["approvals"][0]["next_action"] == "/runs/invoice-run-1/approve"
    assert result["approvals"][1]["next_action"] == "/reminders/7/approve"
