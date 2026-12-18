from datetime import date
from decimal import Decimal

import pytest

from infer import api, payables
from infer.chat_intents import detect_chat_intent
from infer.tally.mapping import resolve_mapping
from infer.tally.payments import (
    build_vendor_payment_plan,
    check_vendor_payment_eligibility,
    generate_vendor_payment_export,
)

AS_OF = date(2026, 12, 15)
COMPANY = {"company_name": "Demo Retail Pvt Ltd", "company_gstin": "27AABCD1234E1Z5"}


def invoice(invoice_id, number, total, paid, *, invoice_date="2026-11-20", due_date=None, supplier="Sharma Traders & Co.", gstin="27AAAAA0000A1Z5"):
    return {
        "invoice_id": invoice_id,
        "invoice_number": number,
        "invoice_date": invoice_date,
        "due_date": due_date,
        "total_amount": total,
        "amount_paid": paid,
        "candidate": {
            "supplier_name": supplier,
            "supplier_gstin": gstin,
            "invoice_number": number,
        },
    }


def test_record_vendor_payment_rejects_mixed_supplier_allocations(monkeypatch):
    rows = {
        1: invoice(1, "INV-1", "1000.00", "0", supplier="Sharma Traders & Co."),
        2: invoice(2, "INV-2", "1000.00", "0", supplier="Gupta Wholesale"),
    }
    saved = []
    monkeypatch.setattr(
        payables, "get_posted_invoice_by_id", lambda invoice_id: rows[invoice_id]
    )
    monkeypatch.setattr(
        payables, "get_posted_invoice_by_number", lambda number: None
    )
    monkeypatch.setattr(
        payables,
        "create_vendor_payment_record",
        lambda **kwargs: saved.append(kwargs) or {"id": 1, **kwargs},
    )

    with pytest.raises(payables.VendorPaymentError, match="same supplier"):
        payables.record_vendor_payment(
            amount="1500",
            allocations=[
                {"invoice_id": 1, "amount": "500"},
                {"invoice_id": 2, "amount": "500"},
            ],
        )
    assert saved == []


def test_record_vendor_payment_reports_concurrent_allocation_conflict(monkeypatch):
    from infer.database import VendorPaymentConflict

    rows = {
        1: invoice(1, "INV-1", "1000.00", "0", supplier="Sharma Traders & Co."),
    }
    monkeypatch.setattr(
        payables, "get_posted_invoice_by_id", lambda invoice_id: rows[invoice_id]
    )
    monkeypatch.setattr(
        payables, "get_posted_invoice_by_number", lambda number: None
    )
    monkeypatch.setattr(
        payables,
        "create_vendor_payment_record",
        lambda **kwargs: (_ for _ in ()).throw(
            VendorPaymentConflict(
                "Allocation for invoice INV-1 exceeds the remaining balance."
            )
        ),
    )

    with pytest.raises(payables.VendorPaymentError, match="exceeds the remaining balance"):
        payables.record_vendor_payment(
            supplier_name="Sharma Traders & Co.",
            amount="500",
            allocations=[{"invoice_id": 1, "amount": "500"}],
        )


def test_record_vendor_payment_allows_same_supplier_allocations(monkeypatch):
    rows = {
        1: invoice(1, "INV-1", "1000.00", "0", supplier="Sharma Traders & Co."),
        2: invoice(2, "INV-2", "1000.00", "0", supplier="sharma traders and co"),
    }
    saved = []
    monkeypatch.setattr(
        payables, "get_posted_invoice_by_id", lambda invoice_id: rows[invoice_id]
    )
    monkeypatch.setattr(
        payables, "get_posted_invoice_by_number", lambda number: None
    )
    monkeypatch.setattr(
        payables,
        "create_vendor_payment_record",
        lambda **kwargs: saved.append(kwargs) or {"id": 1, **kwargs},
    )

    payables.record_vendor_payment(
        amount="1000",
        allocations=[
            {"invoice_id": 1, "amount": "500"},
            {"invoice_id": 2, "amount": "500"},
        ],
    )

    assert saved
    assert all(
        set(item) == {"invoice_id", "invoice_number", "amount"}
        for item in saved[0]["allocations"]
    )
    assert saved[0]["supplier_name"] == "Sharma Traders & Co."


def test_payables_report_computes_due_dates_ageing_and_partial_bills():
    report = payables.build_payables_report(
        [
            invoice(1, "INV-1", "10000.00", "4000.00", invoice_date="2026-11-20"),
            invoice(2, "INV-2", "5000.00", "0", invoice_date="2026-12-10"),
            invoice(3, "INV-3", "3000.00", "0", invoice_date="2026-09-01", due_date="2026-10-01"),
        ],
        [{"supplier_key": "sharma traders and co", "supplier_name": "Sharma Traders & Co.", "credit_days": 15}],
        AS_OF,
    )
    assert report["totals"]["outstanding"] == "14000.00"
    assert report["totals"]["paid"] == "4000.00"
    assert report["totals"]["overdue_amount"] == "9000.00"
    assert report["totals"]["not_due"] == "5000.00"
    assert report["ageing"]["not_due"] == "5000.00"
    assert report["ageing"]["days_1_30"] == "6000.00"
    assert report["ageing"]["days_61_90"] == "3000.00"

    bills = {bill["invoice_number"]: bill for bill in report["bills"]}
    assert bills["INV-1"]["status"] == "partial"
    assert bills["INV-1"]["due_date"] == "2026-12-05"
    assert bills["INV-1"]["days_overdue"] == 10
    assert bills["INV-2"]["status"] == "unpaid"
    assert bills["INV-2"]["due_date"] == "2026-12-25"
    assert not bills["INV-2"]["overdue"]
    assert bills["INV-3"]["overdue"]

    vendor = report["vendors"][0]
    assert vendor["name"] == "Sharma Traders & Co."
    assert vendor["outstanding"] == "14000.00"
    assert vendor["overdue_amount"] == "9000.00"
    assert vendor["oldest_due_days"] == 75
    assert vendor["next_due_date"] == "2026-12-25"


def test_parse_payment_command_reads_invoice_amount_mode_and_reference():
    parsed = payables.parse_payment_command(
        "mark INV-1042 paid 5000 by UPI ref UTR1234"
    )
    assert parsed["invoice_number"] == "INV-1042"
    assert parsed["amount"] == Decimal(5000)
    assert parsed["mode"] == "upi"
    assert parsed["reference"] == "UTR1234"

    parsed = payables.parse_payment_command("paid 2500 cash")
    assert parsed["invoice_number"] is None
    assert parsed["amount"] == Decimal(2500)
    assert parsed["mode"] == "cash"


def test_prepare_mark_paid_confirms_full_balance_when_amount_is_missing(monkeypatch):
    row = invoice(7, "INV-1042", "11800.00", "5000.00", invoice_date="2026-12-01")
    monkeypatch.setattr(payables, "get_posted_invoice_by_number", lambda number: row)
    result = payables.prepare_mark_paid("mark INV-1042 paid", "english")
    assert result["status"] == "confirm"
    pending = result["pending"]
    assert pending["supplier_name"] == "Sharma Traders & Co."
    assert pending["amount"] == "6800.00"
    assert pending["allocations"][0]["invoice_id"] == 7
    assert pending["allocations"][0]["amount"] == "6800.00"


def test_vendor_payment_tally_plan_debits_supplier_and_credits_bank():
    mapping = resolve_mapping(COMPANY, None, "Sharma Traders & Co.")
    payment = {
        "vendor_payment_id": 9,
        "payment_date": "2026-12-15",
        "supplier_key": "sharma traders and co",
        "supplier_name": "Sharma Traders & Co.",
        "amount": "7000.00",
        "mode": "bank",
        "reference": "UPI-1",
        "narration": "part payment",
        "allocations": [
            {"invoice_id": 1, "invoice_number": "INV-1", "amount": "5000.00"},
            {"invoice_id": 2, "invoice_number": "INV-2", "amount": "2000.00"},
        ],
    }
    plan = build_vendor_payment_plan(payment, mapping)
    assert plan.balance() == 0
    assert plan.voucher_type == "Payment"
    assert plan.lines[0].role == "supplier" and plan.lines[0].amount == Decimal(-7000)
    assert plan.lines[1].role == "bank" and plan.lines[1].amount == Decimal(7000)
    assert [item[0] for item in plan.bill_allocations] == ["INV-1", "INV-2"]
    assert all(item[2] < 0 for item in plan.bill_allocations)

    eligibility = check_vendor_payment_eligibility(payment, mapping)
    assert eligibility.eligible
    generated = generate_vendor_payment_export(payment, mapping, "xml")
    assert generated.file_name.startswith("ledgerflow_vendor_payment_")
    assert generated.summary["vendor_payment_id"] == 9
    assert generated.summary["allocations"][0]["invoice_number"] == "INV-1"


def test_vendor_payment_cash_plan_uses_cash_ledger():
    mapping = resolve_mapping(COMPANY, None, "Sharma Traders & Co.")
    payment = {
        "vendor_payment_id": 10,
        "payment_date": "2026-12-15",
        "supplier_name": "Sharma Traders & Co.",
        "amount": "1000.00",
        "mode": "cash",
        "reference": None,
        "allocations": [],
    }
    plan = build_vendor_payment_plan(payment, mapping)
    assert plan.balance() == 0
    assert plan.lines[1].ledger == "Cash"
    assert plan.bill_allocations[0][1] == "On Account"


def test_vendor_payment_route(monkeypatch):
    monkeypatch.setattr(
        api,
        "record_vendor_payment",
        lambda **kwargs: {
            "vendor_payment_id": 4,
            "supplier_name": kwargs["supplier_name"],
            "amount": str(kwargs["amount"]),
        },
    )
    monkeypatch.setattr(api, "generate_payables_report", lambda: {"totals": {"outstanding": "0.00"}})
    result = api.create_vendor_payment_record_route(
        {"supplier_name": "Sharma Traders", "amount": "500", "invoice_number": "INV-1"}
    )
    assert result["payment"]["vendor_payment_id"] == 4


def guided_snapshot(
    *,
    vendors=None,
    bills=None,
):
    return {
        "vendors": vendors
        if vendors is not None
        else [
            {
                "key": "sharma traders and co",
                "name": "Sharma Traders & Co.",
                "outstanding": "1000.00",
                "open_invoices": 1,
            },
            {
                "key": "gupta supplies",
                "name": "Gupta Supplies",
                "outstanding": "4500.00",
                "open_invoices": 1,
            },
        ],
        "bills": bills
        if bills is not None
        else [
            {
                "invoice_id": 1,
                "invoice_number": "DEMO-001",
                "supplier_key": "sharma traders and co",
                "supplier_name": "Sharma Traders & Co.",
                "balance": "1000.00",
                "total_amount": "1000.00",
                "amount_paid": "0",
                "due_date": "2026-12-20",
                "status": "unpaid",
            },
            {
                "invoice_id": 2,
                "invoice_number": "DEMO-002",
                "supplier_key": "sharma traders and co",
                "supplier_name": "Sharma Traders & Co.",
                "balance": "500.00",
                "total_amount": "500.00",
                "amount_paid": "0",
                "due_date": "2026-12-10",
                "status": "unpaid",
            },
        ],
    }


def test_guided_flow_vendor_bill_details_and_confirm(monkeypatch):
    monkeypatch.setattr(payables, "generate_payables_report", lambda: guided_snapshot())
    start = payables.start_vendor_payment_flow("record payment", "english")
    assert start["status"] == "pick_vendor"
    assert "Sharma Traders & Co." in start["reply"]
    assert "Gupta Supplies" in start["reply"]

    vendor_step = payables.advance_vendor_payment_flow(
        start["slots"], "1", "english"
    )
    assert vendor_step["status"] == "pick_bill"
    assert "DEMO-001" in vendor_step["reply"]
    assert "ACCOUNT" in vendor_step["reply"]
    assert vendor_step["slots"]["supplier_key"] == "sharma traders and co"

    bill_step = payables.advance_vendor_payment_flow(
        vendor_step["slots"], "DEMO-001", "english"
    )
    assert bill_step["status"] == "enter_details"
    assert "FULL" in bill_step["reply"]

    confirm = payables.advance_vendor_payment_flow(
        bill_step["slots"], "500 UPI UTR123", "english"
    )
    assert confirm["status"] == "confirm"
    pending = confirm["pending"]
    assert pending["supplier_name"] == "Sharma Traders & Co."
    assert pending["invoice_number"] == "DEMO-001"
    assert pending["amount"] == "500.00"
    assert pending["mode"] == "upi"
    assert pending["reference"] == "UTR123"
    assert pending["allocations"][0]["amount"] == "500.00"
    assert "Confirm payment" in confirm["reply"]
    assert "₹500.00" in confirm["reply"]


def test_guided_flow_full_overpayment_and_on_account(monkeypatch):
    monkeypatch.setattr(payables, "generate_payables_report", lambda: guided_snapshot())
    start = payables.start_vendor_payment_flow("record payment", "english")

    def to_details(text):
        vendor = payables.advance_vendor_payment_flow(start["slots"], "1", "english")
        return payables.advance_vendor_payment_flow(vendor["slots"], text, "english")

    full = payables.advance_vendor_payment_flow(to_details("1")["slots"], "full", "english")
    assert full["status"] == "confirm"
    assert full["pending"]["amount"] == "1000.00"
    assert full["pending"]["allocations"][0]["amount"] == "1000.00"

    overpay = payables.advance_vendor_payment_flow(
        to_details("1")["slots"], "1500 cash", "english"
    )
    assert overpay["pending"]["amount"] == "1500.00"
    assert overpay["pending"]["allocations"][0]["amount"] == "1000.00"
    assert overpay["pending"]["mode"] == "cash"
    assert "₹500.00 on account" in overpay["reply"]

    account = payables.advance_vendor_payment_flow(
        to_details("account")["slots"], "500 cash", "english"
    )
    assert account["status"] == "confirm"
    assert account["pending"]["allocations"] == []
    assert account["pending"]["invoice_id"] is None
    assert "On account" in account["reply"]
    assert "₹500.00" in account["reply"]


def test_guided_flow_cancel_ambiguous_and_invalid_inputs(monkeypatch):
    monkeypatch.setattr(payables, "generate_payables_report", lambda: guided_snapshot())
    start = payables.start_vendor_payment_flow("record payment", "english")
    cancelled = payables.advance_vendor_payment_flow(start["slots"], "cancel", "english")
    assert cancelled["status"] == "cancelled"

    unknown = payables.advance_vendor_payment_flow(start["slots"], "Nobody", "english")
    assert unknown["status"] == "pick_vendor"
    assert "couldn't find" in unknown["reply"]

    ambiguous_vendors = [
        {"key": "sharma traders", "name": "Sharma Traders", "outstanding": "100.00", "open_invoices": 1},
        {"key": "sharma supplies", "name": "Sharma Supplies", "outstanding": "200.00", "open_invoices": 1},
    ]
    monkeypatch.setattr(
        payables,
        "generate_payables_report",
        lambda: guided_snapshot(vendors=ambiguous_vendors),
    )
    ambiguous = payables.advance_vendor_payment_flow(start["slots"], "Sharma", "english")
    assert ambiguous["status"] == "pick_vendor"
    assert "More than one vendor" in ambiguous["reply"]

    monkeypatch.setattr(payables, "generate_payables_report", lambda: guided_snapshot())
    vendor = payables.advance_vendor_payment_flow(start["slots"], "1", "english")
    bad_bill = payables.advance_vendor_payment_flow(vendor["slots"], "INV-999", "english")
    assert bad_bill["status"] == "pick_bill"
    assert "couldn't find that open bill" in bad_bill["reply"]

    bad_amount = payables.advance_vendor_payment_flow(
        payables.advance_vendor_payment_flow(vendor["slots"], "1", "english")["slots"],
        "not a number",
        "english",
    )
    assert bad_amount["status"] == "enter_details"
    assert "amount greater than zero" in bad_amount["reply"]


def test_guided_flow_initial_details_skip_details_step(monkeypatch):
    monkeypatch.setattr(payables, "generate_payables_report", lambda: guided_snapshot())
    start = payables.start_vendor_payment_flow("record payment 500 UPI UTR9", "english")
    assert start["slots"]["amount"] == "500.00"
    assert start["slots"]["mode"] == "upi"
    vendor = payables.advance_vendor_payment_flow(start["slots"], "1", "english")
    bill = payables.advance_vendor_payment_flow(vendor["slots"], "oldest", "english")
    assert bill["status"] == "confirm"
    assert bill["pending"]["amount"] == "500.00"
    assert bill["pending"]["reference"] == "UTR9"


def test_guided_flow_oldest_and_wallet_pending_wiring(monkeypatch):
    monkeypatch.setattr(payables, "generate_payables_report", lambda: guided_snapshot())
    start = payables.start_vendor_payment_flow("record payment", "english")
    vendor = payables.advance_vendor_payment_flow(start["slots"], "1", "english")
    oldest = payables.advance_vendor_payment_flow(vendor["slots"], "oldest", "english")
    assert oldest["status"] == "enter_details"
    assert "DEMO-002" in oldest["reply"]

    captured: list[tuple[str, dict]] = []
    monkeypatch.setattr(api, "save_chat_session", lambda cid, context: captured.append((cid, context)))
    api._remember_vendor_payment_pending("chat:1", start)
    assert captured[-1][1]["dialogue"]["pending_intent"] == "vendor_payment_flow"

    monkeypatch.setattr(
        api,
        "advance_vendor_payment_flow",
        lambda slots, text, language: {
            "status": "confirm",
            "pending": {"supplier_name": "Sharma Traders & Co.", "amount": "500.00"},
            "reply": "Confirm payment...",
        },
    )
    reply = api._answer_pending_dialogue(
        "chat:1",
        {"dialogue": {"pending_intent": "vendor_payment_flow", "pending_slots": {"step": "details"}}},
        "500 UPI",
        "english",
    )
    assert reply == "Confirm payment..."
    assert captured[-1][1]["dialogue"]["pending_intent"] == "vendor_payment"


def test_guided_flow_intent_and_api_start(monkeypatch):
    assert detect_chat_intent("record payment") == "mark_paid"
    assert detect_chat_intent("payment record karo") == "mark_paid"
    assert payables.is_guided_payment_request("record payment") is True
    assert payables.is_guided_payment_request("mark INV-1042 paid 500") is False

    result = {
        "status": "pick_vendor",
        "slots": {"step": "vendor"},
        "reply": "Which vendor do you want to pay?",
    }
    monkeypatch.setattr(api, "prepare_mark_paid", lambda *args, **kwargs: {"status": "no_invoice"})
    monkeypatch.setattr(api, "start_vendor_payment_flow", lambda text, language: result)
    reply, data = api.answer_chat_intent(
        "mark_paid",
        {"message": "record payment", "invoice_number": "DEMO-001"},
        "english",
    )
    assert reply == result["reply"]
    assert data["status"] == "pick_vendor"


def test_pending_vendor_payment_confirmation_on_account_reply(monkeypatch):
    captured: list[tuple[str, dict]] = []
    monkeypatch.setattr(api, "save_chat_session", lambda cid, context: captured.append((cid, context)))
    monkeypatch.setattr(
        api,
        "confirm_mark_paid",
        lambda pending: {"amount": "500.00", "supplier_name": "Sharma Traders & Co."},
    )
    reply = api._answer_pending_dialogue(
        "chat:1",
        {
            "dialogue": {
                "pending_intent": "vendor_payment",
                "pending_slots": {
                    "supplier_name": "Sharma Traders & Co.",
                    "amount": "500.00",
                    "mode": "upi",
                    "allocations": [],
                },
            }
        },
        "yes",
        "english",
    )
    assert "on account" in reply
    assert captured[-1][1]["dialogue"]["pending_intent"] is None
