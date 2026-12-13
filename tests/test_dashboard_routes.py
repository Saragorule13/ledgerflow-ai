import pytest
from fastapi import HTTPException

from infer import api


class FakeGraph:
    def __init__(self):
        self.calls = []

    def invoke(self, state, config):
        self.calls.append((state, config))
        return {"status": "needs_approval"}


@pytest.fixture
def fake_graph(monkeypatch):
    graph = FakeGraph()
    monkeypatch.setattr(api.app.state, "invoice_graph", graph, raising=False)
    return graph


def test_override_moves_held_run_to_approval_with_reason(monkeypatch, fake_graph):
    recorded = {}
    monkeypatch.setattr(
        api,
        "get_approval_run",
        lambda run_id: {"run_id": run_id, "status": "held", "candidate": {"invoice_number": "INV-1"}},
    )
    monkeypatch.setattr(
        api,
        "override_held_approval_run",
        lambda run_id, reason: recorded.update(run_id=run_id, reason=reason),
    )

    result = api.override_held_invoice("run-1", {"reason": "Supplier confirmed by phone"})

    assert result["status"] == "needs_approval"
    assert recorded == {"run_id": "run-1", "reason": "Supplier confirmed by phone"}
    assert fake_graph.calls[0][1] == {"configurable": {"thread_id": "run-1"}}


def test_override_requires_a_reason(fake_graph):
    with pytest.raises(HTTPException) as error:
        api.override_held_invoice("run-1", {"reason": " "})

    assert error.value.status_code == 400
    assert fake_graph.calls == []


def test_override_rejects_runs_that_are_not_held(monkeypatch, fake_graph):
    monkeypatch.setattr(
        api,
        "get_approval_run",
        lambda run_id: {"run_id": run_id, "status": "posted", "candidate": {}},
    )

    with pytest.raises(HTTPException) as error:
        api.override_held_invoice("run-1", {"reason": "Looks fine to me"})

    assert error.value.status_code == 409
    assert fake_graph.calls == []


def test_list_runs_rejects_unknown_status():
    with pytest.raises(HTTPException) as error:
        api.list_runs(status="bogus", limit=10)

    assert error.value.status_code == 400


def test_simulator_answers_payment_status_from_records(monkeypatch):
    monkeypatch.setattr(api.settings, "app_env", "local")
    monkeypatch.setattr(api, "handle_tally_setup_text", lambda conversation_id, text, actor, language_hint=None: None)
    monkeypatch.setattr(api, "get_pending_approval_runs", lambda: [])
    monkeypatch.setattr(api, "list_approval_runs", lambda limit=200: [])
    monkeypatch.setattr(api, "get_pending_reminder_drafts", lambda: [])
    monkeypatch.setattr(api, "list_posted_invoices", lambda: [])
    monkeypatch.setattr(
        api,
        "list_payments",
        lambda: [
            {
                "utr": "UPI-1",
                "payer_name": "Sharma",
                "amount": "5000.00",
                "match_status": "partial",
                "matched_invoice_number": "INV-1042",
                "invoice_total": "11800.00",
                "created_at": "2026-12-04T10:00:00+00:00",
            }
        ],
    )

    result = api.simulate_dashboard_chat({"message": "Iska payment pending hai kya?"})

    assert result["intent"] == "payment_status"
    assert result["language"] == "hinglish"
    assert "₹6,800.00 remaining" in result["reply"]


def test_vendor_registration_accepts_natural_phrasing():
    assert api.is_vendor_registration_request("add this vendor")
    assert api.is_vendor_registration_request("register this supplier")
    assert api.is_vendor_registration_request("isko vendor list mein add karo")


def test_supplier_context_overrides_last_invoice_focus(monkeypatch):
    monkeypatch.setattr(
        api,
        "list_approval_runs",
        lambda limit=200: [
            {
                "run_id": "sharma-run",
                "status": "posted",
                "candidate": {
                    "supplier_name": "Sharma Traders & Co.",
                    "supplier_gstin": "27AABCU9603R1ZM",
                    "invoice_number": "INV-SHARMA-1",
                    "total_amount": "11800.00",
                },
            },
            {
                "run_id": "gupta-run",
                "status": "posted",
                "candidate": {
                    "supplier_name": "Gupta Wholesale",
                    "supplier_gstin": "27AAACG1234A1ZQ",
                    "invoice_number": "INV-GUPTA-1",
                    "total_amount": "9000.00",
                },
            },
        ],
    )
    monkeypatch.setattr(
        api,
        "list_payments",
        lambda limit=200: [
            {
                "amount": "5000.00",
                "matched_invoice_number": "INV-SHARMA-1",
            }
        ],
    )

    context = api.resolve_supplier_context("Sharma ka payment pending hai?")

    assert context["supplier_name"] == "Sharma Traders & Co."
    assert context["latest_invoice_number"] == "INV-SHARMA-1"
    assert context["invoices"][0]["amount_due"] == "6800.00"


def test_supplier_context_does_not_match_on_generic_business_word(monkeypatch):
    monkeypatch.setattr(
        api,
        "list_approval_runs",
        lambda limit=200: [
            {
                "run_id": "demo-run",
                "status": "held",
                "candidate": {
                    "supplier_name": "Demo Supplies Ltd.",
                    "supplier_gstin": "27AAACD1234A1ZQ",
                    "invoice_number": "DEMO-1",
                    "total_amount": "1180.00",
                },
            }
        ],
    )

    assert api.resolve_supplier_context("BluePeak Office Supplies Pvt. Ltd. GSTIN 27AABCB1234D1Z5") is None


def test_simulator_reuses_persisted_supplier_session(monkeypatch):
    saved = []
    monkeypatch.setattr(api.settings, "app_env", "local")
    monkeypatch.setattr(api, "handle_tally_setup_text", lambda conversation_id, text, actor, language_hint=None: None)
    monkeypatch.setattr(
        api,
        "get_chat_session",
        lambda conversation_id: {
            "conversation_id": conversation_id,
            "active_supplier_name": "Sharma Traders & Co.",
            "active_supplier_gstin": "27AABCU9603R1ZM",
            "active_invoice_number": "INV-SHARMA-1",
            "active_run_id": "sharma-run",
            "language": "hinglish",
        },
    )
    monkeypatch.setattr(api, "save_chat_session", lambda conversation_id, context: saved.append((conversation_id, context)))
    monkeypatch.setattr(api, "get_pending_approval_runs", lambda: [])
    monkeypatch.setattr(api, "get_pending_reminder_drafts", lambda: [])
    monkeypatch.setattr(
        api,
        "list_posted_invoices",
        lambda: [{"invoice_number": "INV-SHARMA-1", "total_amount": "11800.00"}],
    )
    monkeypatch.setattr(
        api,
        "list_approval_runs",
        lambda limit=200: [
            {
                "run_id": "sharma-run",
                "status": "posted",
                "candidate": {
                    "supplier_name": "Sharma Traders & Co.",
                    "supplier_gstin": "27AABCU9603R1ZM",
                    "invoice_number": "INV-SHARMA-1",
                    "total_amount": "11800.00",
                },
            }
        ],
    )
    monkeypatch.setattr(
        api,
        "list_payments",
        lambda limit=200: [{"amount": "5000.00", "matched_invoice_number": "INV-SHARMA-1"}],
    )

    result = api.simulate_dashboard_chat({"message": "Iska payment pending hai?", "conversation_id": "demo-1"})

    assert result["intent"] == "payment_status"
    assert result["language"] == "hinglish"
    assert "₹6,800.00 remaining" in result["reply"]
    assert saved[-1][0] == "simulator:demo-1"
    assert saved[-1][1]["active_supplier_name"] == "Sharma Traders & Co."


def test_chat_can_register_vendor_from_held_invoice(monkeypatch):
    registered = []
    monkeypatch.setattr(
        api,
        "get_approval_run_detail",
        lambda run_id: {
            "run_id": run_id,
            "status": "held",
            "candidate": {
                "supplier_name": "NovaCraft Electricals Pvt. Ltd.",
                "supplier_gstin": "27AAXCN6482B1Z7",
            },
            "rule_results": [
                {"rule_name": "party_match", "status": "hold", "reason": "New supplier."}
            ],
        },
    )
    monkeypatch.setattr(api, "register_party_from_chat", lambda *args: registered.append(args))
    monkeypatch.setattr(api, "generate_invoice_reply", lambda facts, language, fallback: fallback)

    reply, data = api.register_vendor_from_run("run-nova", "english")

    assert data["status"] == "registered"
    assert data["supplier_name"] == "NovaCraft Electricals Pvt. Ltd."
    assert registered == [("NovaCraft Electricals Pvt. Ltd.", "27AAXCN6482B1Z7", "english", "run-nova")]
    assert "added" in reply
