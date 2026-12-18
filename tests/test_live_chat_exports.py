from infer import api
from infer.schemas.inbound import InboundMessage


def _active_message(text: str) -> InboundMessage:
    return InboundMessage(
        message_id="m-live-export",
        sender_id="919999999999",
        message_type="text",
        text=text,
    )


def _patch_contact(monkeypatch):
    sent = []
    monkeypatch.setattr(api.settings, "whatsapp_admin_numbers", "919999999999")
    monkeypatch.setattr(api, "handle_tally_setup_text", lambda *args, **kwargs: None)
    monkeypatch.setattr(api, "get_whatsapp_contact", lambda sender: {
        "phone_number": "919999999999",
        "party_name": "Sharma Traders & Co.",
        "status": "active",
        "language": "english",
        "gstin": "27AAAAA0000A1Z5",
    })
    monkeypatch.setattr(api, "get_whatsapp_onboarding", lambda sender: None)
    monkeypatch.setattr(api, "get_chat_session", lambda conversation_id: {
        "active_run_id": "run-1",
        "active_invoice_number": "INV-1042",
        "language": "english",
    })
    monkeypatch.setattr(api, "get_pending_approval_runs", list)
    monkeypatch.setattr(api, "update_whatsapp_message", lambda *args, **kwargs: None)
    monkeypatch.setattr(api, "send_whatsapp_text", lambda *args: sent.append(args))
    monkeypatch.setattr(api, "list_approval_runs", lambda limit=100: [])
    return sent


def test_live_chat_tally_export_command(monkeypatch):
    sent = _patch_contact(monkeypatch)
    calls = []
    monkeypatch.setattr(
        api,
        "create_tally",
        lambda run_id, export_format: calls.append((run_id, export_format))
        or {
            "export_id": 42,
            "invoice_number": "INV-1042",
            "file_name": "ledgerflow_INV-1042.xml",
            "summary": {"total_amount": "11800.00"},
        },
    )

    api.handle_whatsapp_text(_active_message("Export to TallyPrime"), {})

    assert calls == [("run-1", "xml")]
    assert sent
    reply = sent[-1][1]
    assert "TallyPrime purchase voucher ready" in reply
    assert "ledgerflow_INV-1042.xml" in reply
    assert "/backend/tally-exports/42/download" in reply


def test_live_chat_zoho_push_command(monkeypatch):
    sent = _patch_contact(monkeypatch)
    calls = []
    monkeypatch.setattr(
        api,
        "push_zoho_bill",
        lambda run_id, actor: calls.append((run_id, actor))
        or {
            "status": "created",
            "demo_non_gst": True,
            "reconciled": False,
            "push": {"bill_number": "INV-1042", "zoho_bill_id": "ZB-1"},
            "bill_url": "https://books.zoho.com/app#/bills/ZB-1",
            "preview": {"total": "11800.00"},
        },
    )

    api.handle_whatsapp_text(_active_message("Push to Zoho Books"), {})

    assert calls == [("run-1", "whatsapp:919999999999")]
    assert sent
    reply = sent[-1][1]
    assert "INV-1042" in reply
    assert "https://books.zoho.com/app#/bills/ZB-1" in reply
    assert "Demo mode" in reply


def test_live_chat_exports_require_owner(monkeypatch):
    sent = _patch_contact(monkeypatch)
    monkeypatch.setattr(api.settings, "whatsapp_admin_numbers", "")
    monkeypatch.setattr(
        api, "get_business_profile", lambda: {"owner_phone": "918888888888"}
    )
    monkeypatch.setattr(
        api,
        "push_zoho_bill",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("non-owner must not push to Zoho")
        ),
    )
    monkeypatch.setattr(
        api,
        "create_tally",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("non-owner must not export to Tally")
        ),
    )

    api.handle_whatsapp_text(_active_message("Push to Zoho Books"), {})
    api.handle_whatsapp_text(_active_message("Export to TallyPrime"), {})

    assert len(sent) == 2
    assert all("account owner" in args[1] for args in sent)


def test_live_chat_zoho_blocked_reports_blockers(monkeypatch):
    sent = _patch_contact(monkeypatch)
    monkeypatch.setattr(
        api,
        "push_zoho_bill",
        lambda run_id, actor: (_ for _ in ()).throw(
            api.ZohoBlocked(["Map the purchase account first."])
        ),
    )

    api.handle_whatsapp_text(_active_message("Export to Zoho Books"), {})

    assert sent
    assert "Map the purchase account first." in sent[-1][1]


def test_export_command_classification_does_not_steal_setup_or_onboarding():
    assert api.is_tally_export_request("Export to TallyPrime")
    assert api.is_tally_export_request("add this invoice to tally")
    assert not api.is_tally_export_request("Set up TallyPrime")

    assert api.is_zoho_push_request("Push to Zoho Books")
    assert api.is_zoho_push_request("Export to Zoho Books")
    assert not api.is_zoho_push_request("Zoho Books")
    assert not api.is_zoho_push_request("Set up Zoho Books")
    assert not api.is_zoho_push_request("Connect Zoho Books")
