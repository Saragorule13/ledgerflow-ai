import json
from dataclasses import replace
from decimal import Decimal
from xml.etree import ElementTree

import pytest

from infer.rules.invoice_rules import validate_invoice_totals
from infer.schemas.invoice import InvoiceCandidate
from infer.tally import service
from infer.tally.debit_notes import generate_debit_note, reverse_plan
from infer.tally.eligibility import check_export_eligibility
from infer.tally.export import build_voucher_plan, generate_export
from infer.tally.mapping import MappedValue, resolve_mapping
from infer.tally.payments import (
    build_payment_plan,
    check_payment_eligibility,
    generate_payment_export,
)

COMPANY = {"company_name": "Demo Retail Pvt Ltd", "company_gstin": "27AABCD1234E1Z5"}
SUPPLIER = "Sharma Traders & Co."

PAYMENT = {
    "payment_id": 3,
    "transaction_date": "2026-12-04",
    "utr": "UPI-778812",
    "payer_name": SUPPLIER,
    "amount": "5000.00",
    "narration": "part payment",
    "match_status": "partial",
    "matched_invoice_number": "INV-1042",
    "invoice_total": "11800.00",
    "amount_due": "6800.00",
}


def invoice() -> InvoiceCandidate:
    return InvoiceCandidate.model_validate(
        {
            "supplier_name": SUPPLIER,
            "supplier_gstin": "27AAAAA0000A1Z5",
            "invoice_number": "INV-1042",
            "invoice_date": "2026-12-05",
            "currency": "INR",
            "subtotal": "10000.00",
            "tax_amount": "1800.00",
            "total_amount": "11800.00",
            "line_items": [
                {
                    "description": "Office stationery bundle",
                    "quantity": "20",
                    "unit_price": "500.00",
                    "tax_rate": "18",
                    "hsn_code": "4820",
                    "confidence": 0.97,
                }
            ],
            "confidence": 0.97,
            "source": "sie",
        }
    )


def mapping():
    return resolve_mapping(COMPANY, None, SUPPLIER)


# --- Payment voucher ---------------------------------------------------------


def test_payment_plan_balances_and_allocates_the_invoice():
    plan = build_payment_plan(PAYMENT, mapping())
    assert plan.balance() == 0
    assert plan.voucher_type == "Payment"
    assert plan.bill_type == "Agst Ref" and plan.bill_name == "INV-1042"
    assert plan.lines[0].role == "bank" and plan.lines[0].amount == Decimal(-5000)
    assert plan.lines[1].is_party and plan.lines[1].amount == Decimal(5000)


def test_payment_xml_is_an_accounting_voucher_with_bill_allocation():
    generated = generate_payment_export(PAYMENT, mapping(), "xml")
    root = ElementTree.fromstring(generated.content)
    voucher = root.find(".//VOUCHER")
    assert voucher is not None and voucher.attrib["VCHTYPE"] == "Payment"
    assert voucher.findtext("ISINVOICE") == "No"
    assert voucher.findtext("PERSISTEDVIEW") == "Accounting Voucher View"
    bill = voucher.find(".//BILLALLOCATIONS.LIST")
    assert bill is not None
    assert bill.findtext("BILLTYPE") == "Agst Ref"
    amounts = [Decimal(entry.findtext("AMOUNT")) for entry in voucher.findall("LEDGERENTRIES.LIST")]
    assert sum(amounts) == 0
    assert generated.summary["payment_id"] == 3
    assert generated.summary["voucher_type"] == "Payment"


def test_payment_json_is_accounting_view():
    generated = generate_payment_export(PAYMENT, mapping(), "json")
    body = json.loads(generated.content)
    voucher = body["tallymessage"][0]
    assert voucher["metadata"]["objview"] == "Accounting Voucher View"
    assert voucher["isinvoice"] is False
    assert voucher["ledgerentries"][1]["billallocations"][0]["billtype"] == "Agst Ref"


def test_payment_eligibility_blocks_unmatched_and_missing_bank():
    unmatched = {**PAYMENT, "match_status": "unmatched", "matched_invoice_number": None}
    result = check_payment_eligibility(unmatched, mapping())
    assert not result.eligible
    assert any("matched" in blocker for blocker in result.blockers)

    no_bank = replace(mapping(), bank_ledger=MappedValue("", "company"))
    result = check_payment_eligibility(PAYMENT, no_bank)
    assert not result.eligible
    assert any("Bank ledger" in blocker for blocker in result.blockers)


# --- Debit Note --------------------------------------------------------------


def test_debit_note_reverses_every_purchase_line():
    purchase = build_voucher_plan(invoice(), mapping(), "run-1")
    note = reverse_plan(purchase, "Damaged goods returned")
    assert note.voucher_type == "Debit Note"
    assert note.balance() == 0
    assert note.supplier_ledger == purchase.supplier_ledger
    supplier = next(line for line in note.lines if line.role == "supplier")
    purchase_ledger = next(line for line in note.lines if line.role == "purchase")
    assert supplier.amount == Decimal(-11800)
    assert purchase_ledger.amount == Decimal(10000)
    assert "Damaged goods returned" in note.narration


def test_debit_note_file_uses_the_debit_note_voucher_type():
    purchase = build_voucher_plan(invoice(), mapping(), "run-1")
    generated = generate_debit_note(
        invoice(), purchase, mapping(), "run-1", "Damaged goods returned", "xml"
    )
    root = ElementTree.fromstring(generated.content)
    voucher = root.find(".//VOUCHER")
    assert voucher is not None and voucher.attrib["VCHTYPE"] == "Debit Note"
    assert generated.file_name.endswith("_debit_note.xml")
    assert generated.summary["debit_note"] is True
    assert generated.summary["reason"] == "Damaged goods returned"
    amounts = [Decimal(entry.findtext("AMOUNT")) for entry in voucher.findall("LEDGERENTRIES.LIST")]
    assert sum(amounts) == 0


# --- Discount / freight / CESS / RCM ----------------------------------------


def component_invoice(**overrides) -> InvoiceCandidate:
    data = {
        "supplier_name": SUPPLIER,
        "supplier_gstin": "27AAAAA0000A1Z5",
        "invoice_number": "INV-COMP-1",
        "invoice_date": "2026-12-05",
        "currency": "INR",
        "subtotal": "10000.00",
        "discount_amount": "1000.00",
        "freight_amount": "500.00",
        "other_charges_amount": "0",
        "cess_amount": "100.00",
        "tax_amount": "1620.00",
        "total_amount": "11220.00",
        "place_of_supply": "27",
        "line_items": [
            {
                "description": "Office stationery bundle",
                "quantity": "20",
                "unit_price": "500.00",
                "tax_rate": "18",
                "hsn_code": "4820",
                "confidence": 0.97,
            }
        ],
        "confidence": 0.97,
        "source": "sie",
    }
    data.update(overrides)
    return InvoiceCandidate.model_validate(data)


def test_totals_reconcile_discount_freight_and_cess():
    result = validate_invoice_totals(component_invoice())
    assert result.status == "pass", result.reason


def test_discount_charges_and_cess_balance_the_voucher():
    plan = build_voucher_plan(component_invoice(), mapping(), "run-1")
    assert plan.balance() == 0
    roles = {line.role: line.amount for line in plan.lines}
    assert roles["purchase"] == Decimal(-10000)
    assert roles["discount"] == Decimal(1000)
    assert roles["freight"] == Decimal(-500)
    assert roles["cess"] == Decimal(-100)
    assert roles["supplier"] == Decimal(11220)
    assert plan.place_of_supply == "Maharashtra"


def test_component_amounts_are_in_the_export_summary():
    generated = generate_export(
        component_invoice(), mapping(), "run-1", "xml"
    )
    assert generated.summary["discount_amount"] == "1000.00"
    assert generated.summary["freight_amount"] == "500.00"
    assert generated.summary["cess_amount"] == "100.00"
    assert generated.summary["place_of_supply"] == "Maharashtra"


def test_reverse_charge_is_blocked_for_manual_review():
    run_record = {
        "run_id": "run-1",
        "status": "posted",
        "candidate": component_invoice(reverse_charge=True).model_dump(mode="json"),
        "rule_results": [
            {"rule_name": "invoice_totals", "status": "pass", "reason": "ok"},
            {"rule_name": "duplicate_invoice", "status": "pass", "reason": "ok"},
            {"status": "matched", "reason": "ok"},
        ],
        "ledger_entry": {"invoice_id": 7, "status": "posted"},
        "audit_events": [],
    }
    result = check_export_eligibility(run_record, mapping())
    assert not result.eligible
    assert any("Reverse-charge" in blocker for blocker in result.blockers)


# --- service wiring ----------------------------------------------------------


def _patch_mapping(monkeypatch):
    monkeypatch.setattr(service, "get_tally_settings", lambda: COMPANY)
    monkeypatch.setattr(service, "get_tally_supplier_ledger", lambda key: None)


def test_preview_payment_export_uses_the_party_and_bank_ledgers(monkeypatch):
    _patch_mapping(monkeypatch)
    monkeypatch.setattr(service, "get_payment", lambda payment_id: PAYMENT)
    preview = service.preview_payment_export(3)
    assert preview["eligible"] is True
    assert preview["preview"]["summary"]["payment_id"] == 3
    assert preview["preview"]["summary"]["bank_ledger"] == "Bank Account"
    assert preview["preview"]["summary"]["party_ledger"] == SUPPLIER


def test_payment_export_is_stored_with_the_payment_source(monkeypatch):
    _patch_mapping(monkeypatch)
    monkeypatch.setattr(service, "get_payment", lambda payment_id: PAYMENT)
    captured = {}

    def fake_create(run_id, generated, source_type="invoice", source_id=""):
        captured.update(
            run_id=run_id,
            source_type=source_type,
            source_id=source_id,
            summary=generated.summary,
        )
        return {"export_id": 1, **captured}

    monkeypatch.setattr(service, "create_tally_export", fake_create)
    record = service.export_payment(3, force=True)
    assert record["export_id"] == 1
    assert captured["run_id"] is None
    assert captured["source_type"] == "payment" and captured["source_id"] == "3"
    assert captured["summary"]["voucher_type"] == "Payment"


def test_debit_note_requires_a_reason_and_is_stored_under_the_run(monkeypatch):
    with pytest.raises(ValueError):
        service.create_debit_note("run-1", "no")

    _patch_mapping(monkeypatch)
    run_record = {
        "run_id": "run-1",
        "status": "posted",
        "candidate": invoice().model_dump(mode="json"),
        "rule_results": [
            {"rule_name": "invoice_totals", "status": "pass", "reason": "ok"},
            {"rule_name": "duplicate_invoice", "status": "pass", "reason": "ok"},
            {"status": "matched", "reason": "ok"},
        ],
        "ledger_entry": {"invoice_id": 7, "status": "posted"},
        "audit_events": [],
    }
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run_record)
    captured = {}

    def fake_create(run_id, generated, source_type="invoice", source_id=""):
        captured.update(
            run_id=run_id,
            source_type=source_type,
            source_id=source_id,
            summary=generated.summary,
        )
        return {"export_id": 2, **captured}

    monkeypatch.setattr(service, "create_tally_export", fake_create)
    record = service.create_debit_note(
        "run-1", "Damaged goods returned", "xml", force=True
    )
    assert record["source_type"] == "debit_note"
    assert record["source_id"] == "run-1"
    assert captured["summary"]["voucher_type"] == "Debit Note"


def test_voucher_routes_call_the_service_without_shadowing(monkeypatch):
    from infer import api

    monkeypatch.setattr(
        api,
        "preview_tally_payment",
        lambda payment_id, export_format: {
            "payment_id": payment_id,
            "format": export_format,
        },
    )
    assert api.preview_payment_tally_export(3, "xml")["payment_id"] == 3

    monkeypatch.setattr(
        api,
        "preview_tally_debit_note",
        lambda run_id, export_format: {"run_id": run_id, "format": export_format},
    )
    assert api.preview_debit_note_route("run-1", "xml")["run_id"] == "run-1"
