from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from infer import api
from infer.chat_intents import detect_chat_intent
from infer.reports import (
    REPORT_TIMEZONE,
    build_vendor_report,
    parse_report_period,
    period_window,
    report_text,
)

AS_OF = date(2026, 12, 14)
COMPANY_GSTIN = "27AABCD1234E1Z5"
INTRA_GSTIN = "27AAAAA0000A1Z5"
INTER_GSTIN = "29BBBBB0000B1Z5"


def invoice(
    invoice_id: int,
    number: str,
    supplier: str,
    total: str,
    tax: str,
    *,
    subtotal: str | None = None,
    gstin: str | None = INTRA_GSTIN,
    invoice_date: date = AS_OF,
    discount: str = "0",
    freight: str = "0",
    other: str = "0",
    cess: str = "0",
) -> dict:
    candidate = {
        "supplier_name": supplier,
        "supplier_gstin": gstin,
        "invoice_number": number,
        "invoice_date": invoice_date.isoformat(),
        "subtotal": subtotal if subtotal is not None else total,
        "discount_amount": discount,
        "freight_amount": freight,
        "other_charges_amount": other,
        "cess_amount": cess,
        "tax_amount": tax,
        "total_amount": total,
    }
    return {
        "invoice_id": invoice_id,
        "invoice_number": number,
        "invoice_date": invoice_date.isoformat(),
        "total_amount": total,
        "candidate": candidate,
        "created_at": f"{invoice_date.isoformat()}T10:00:00+00:00",
    }


def payment(
    payment_id: int,
    amount: str,
    *,
    payer: str = "Customer",
    status: str = "matched",
    matched_invoice: str | None = "INV-1",
    matched_supplier: str | None = None,
    transaction_date: date = AS_OF,
) -> dict:
    return {
        "payment_id": payment_id,
        "transaction_date": transaction_date.isoformat(),
        "payer_name": payer,
        "amount": amount,
        "match_status": status,
        "matched_invoice_number": matched_invoice,
        "matched_supplier": matched_supplier,
    }


def open_invoice(
    invoice_id: int,
    number: str,
    supplier: str,
    total: str,
    paid: str,
    *,
    tax: str = "0",
    gstin: str | None = INTRA_GSTIN,
    invoice_date: date = AS_OF,
) -> dict:
    candidate = {
        "supplier_name": supplier,
        "supplier_gstin": gstin,
        "invoice_number": number,
        "subtotal": total,
        "tax_amount": tax,
        "total_amount": total,
    }
    return {
        "invoice_id": invoice_id,
        "invoice_number": number,
        "invoice_date": invoice_date.isoformat(),
        "total_amount": total,
        "amount_paid": paid,
        "candidate": candidate,
    }


def build(invoices=None, payments=None, open_invoices=None, approvals=None, gstin=COMPANY_GSTIN):
    return build_vendor_report(
        period_window("monthly", AS_OF),
        invoices or [],
        payments or [],
        open_invoices or [],
        approvals or [],
        gstin,
        as_of=AS_OF,
        generated_at=datetime(2026, 12, 14, 18, 0, tzinfo=REPORT_TIMEZONE),
    )


def test_period_windows_follow_ist_business_calendar():
    weekly = period_window("weekly", date(2026, 12, 16))
    assert weekly.start == date(2026, 12, 14)
    assert weekly.end == date(2026, 12, 16)
    assert weekly.label == "This week"

    monthly = period_window("monthly", AS_OF)
    assert monthly.start == date(2026, 12, 1)

    yearly = period_window("yearly", AS_OF)
    assert yearly.start == date(2026, 4, 1)
    assert yearly.fy_label == "FY 2026-27"

    march = period_window("yearly", date(2026, 3, 31))
    assert march.start == date(2025, 4, 1)
    assert march.fy_label == "FY 2025-26"


def test_parse_report_period_recognizes_english_hinglish_and_hindi():
    assert parse_report_period("monthly report") == "monthly"
    assert parse_report_period("report this week") == "weekly"
    assert parse_report_period("is mahine ka hisaab") == "monthly"
    assert parse_report_period("saal ki report") == "yearly"
    assert parse_report_period("हफ्ते की रिपोर्ट") == "weekly"
    assert parse_report_period("इस साल का हिसाब") == "yearly"

    assert parse_report_period("report this invoice to vendor") is None
    assert parse_report_period("payment status") is None


def test_period_report_does_not_break_the_existing_vendor_report_intent():
    assert detect_chat_intent("monthly report") == "period_report"
    assert detect_chat_intent("report this month") == "period_report"
    assert detect_chat_intent("report this invoice to vendor") == "vendor_report"
    assert detect_chat_intent("tell the supplier this bill is wrong") == "vendor_report"
    assert detect_chat_intent("payment status of INV-1") == "payment_status"


def test_totals_gst_ageing_and_vendor_grouping():
    invoices = [
        invoice(1, "INV-1", "Sharma Traders & Co.", "11800.00", "1800.00", subtotal="10000.00"),
        invoice(2, "INV-2", "Rao Traders", "5900.00", "900.00", subtotal="5000.00", gstin=INTER_GSTIN),
    ]
    payments = [
        payment(1, "5000.00", matched_invoice="INV-1", matched_supplier="Sharma Traders & Co."),
        payment(2, "1000.00", payer="Rao Traders", status="unmatched", matched_invoice=None),
    ]
    open_invoices = [
        open_invoice(1, "INV-1", "Sharma Traders & Co.", "11800.00", "5000.00", invoice_date=AS_OF - timedelta(days=45)),
        open_invoice(2, "INV-2", "Rao Traders", "5900.00", "0", invoice_date=AS_OF - timedelta(days=10)),
    ]

    report = build(invoices, payments, open_invoices)
    totals = report["totals"]
    assert totals["invoice_count"] == 2
    assert totals["purchase_total"] == "17700.00"
    assert totals["tax_amount"] == "2700.00"
    assert totals["payments_received"] == "6000.00"
    assert totals["unmatched_payments"] == 1
    assert totals["unmatched_amount"] == "1000.00"
    assert totals["outstanding"] == "12700.00"
    assert totals["overdue_amount"] == "6800.00"
    assert totals["open_invoices"] == 2

    assert report["gst"] == {
        "cgst": "900.00",
        "sgst": "900.00",
        "igst": "900.00",
        "unclassified": "0.00",
    }
    assert report["ageing"]["current_0_30"] == "5900.00"
    assert report["ageing"]["days_31_60"] == "6800.00"

    vendors = {row["name"]: row for row in report["vendors"]}
    assert vendors["Sharma Traders & Co."]["payments_received"] == "5000.00"
    assert vendors["Sharma Traders & Co."]["outstanding"] == "6800.00"
    assert vendors["Rao Traders"]["payments_received"] == "1000.00"
    assert vendors["Rao Traders"]["outstanding"] == "5900.00"


def test_matched_payment_uses_the_invoice_supplier_not_the_payer_label():
    invoices = [invoice(1, "INV-1", "Sharma Traders & Co.", "11800.00", "1800.00", subtotal="10000.00")]
    payments = [
        payment(1, "5000.00", payer="Walk-in customer", matched_invoice="INV-1", matched_supplier="Sharma Traders & Co."),
    ]
    report = build(invoices, payments)
    sharma = next(row for row in report["vendors"] if row["name"] == "Sharma Traders & Co.")
    assert sharma["payments_received"] == "5000.00"
    assert all(row["name"] != "Walk-in customer" for row in report["vendors"])


def test_overpayment_never_creates_negative_outstanding():
    report = build(
        open_invoices=[open_invoice(1, "INV-1", "Sharma Traders", "1000.00", "1200.00")],
    )
    assert report["totals"]["outstanding"] == "0.00"
    assert report["totals"]["open_invoices"] == 0
    assert report["ageing"]["current_0_30"] == "0.00"


def test_ageing_bucket_boundaries_are_inclusive():
    open_invoices = [
        open_invoice(day, f"INV-{day}", "Sharma Traders", "100.00", "0", invoice_date=AS_OF - timedelta(days=day))
        for day in (30, 31, 60, 61, 90, 91)
    ]
    report = build(open_invoices=open_invoices)
    assert report["ageing"] == {
        "current_0_30": "100.00",
        "days_31_60": "200.00",
        "days_61_90": "200.00",
        "days_90_plus": "100.00",
    }
    assert report["totals"]["overdue_amount"] == "500.00"
    assert report["totals"]["overdue_invoices"] == 5


def test_missing_company_gstin_is_flagged_instead_of_guessed():
    report = build(
        [invoice(1, "INV-1", "Sharma Traders", "1180.00", "180.00", subtotal="1000.00")],
        gstin=None,
    )
    assert report["gst"]["unclassified"] == "180.00"
    assert report["gst"]["cgst"] == "0.00"
    assert any("Company GSTIN is not set" in warning for warning in report["warnings"])


def test_discount_freight_and_cess_affect_taxable_value_only():
    report = build(
        [
            invoice(
                1,
                "INV-1",
                "Sharma Traders",
                "11220.00",
                "1620.00",
                subtotal="10000.00",
                discount="1000.00",
                freight="500.00",
                cess="100.00",
            )
        ],
    )
    assert report["totals"]["taxable_value"] == "9500.00"
    assert report["totals"]["cess_amount"] == "100.00"
    assert report["gst"]["cgst"] == "810.00"
    assert report["gst"]["sgst"] == "810.00"


def test_held_and_pending_are_open_items_not_purchases():
    approvals = [
        {"run_id": "run-1", "status": "held", "candidate": {"supplier_name": "Sharma Traders", "total_amount": "5000"}, "created_at": "2026-12-10T10:00:00+00:00"},
        {"run_id": "run-2", "status": "needs_approval", "candidate": {"supplier_name": "Sharma Traders", "total_amount": "7000"}, "created_at": "2026-12-11T10:00:00+00:00"},
    ]
    report = build(approvals=approvals)
    assert report["totals"]["invoice_count"] == 0
    assert report["totals"]["held"] == 1
    assert report["totals"]["pending"] == 1
    sharma = report["vendors"][0]
    assert sharma["held"] == 1 and sharma["pending"] == 1
    assert sharma["pending_value"] == "12000.00"


def test_no_activity_report_and_text():
    report = build()
    assert report["totals"]["purchase_total"] == "0.00"
    assert "No vendor activity" in report_text(report, "english")


def test_report_text_caps_top_vendors_at_five():
    invoices = [
        invoice(index, f"INV-{index}", f"Vendor {index}", f"{1000 * index}.00", "0")
        for index in range(1, 8)
    ]
    report = build(invoices)
    text = report_text(report, "english")
    assert "Vendor 7" in text and "Vendor 3" in text
    assert "Vendor 2" not in text and "Vendor 1" not in text


def test_report_api_validates_period_and_as_of(monkeypatch):
    monkeypatch.setattr(
        api,
        "generate_vendor_report",
        lambda period, day: {"period": {"key": period}, "as_of": day.isoformat()},
    )
    body = api.get_vendor_report("weekly", "2026-12-14")
    assert body["period"]["key"] == "weekly"
    assert body["as_of"] == "2026-12-14"

    with pytest.raises(HTTPException) as bad_period:
        api.get_vendor_report("fortnightly", None)
    assert bad_period.value.status_code == 400

    with pytest.raises(HTTPException) as bad_date:
        api.get_vendor_report("monthly", "14-12-2026")
    assert bad_date.value.status_code == 400
