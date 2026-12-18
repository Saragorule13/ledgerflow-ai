from decimal import Decimal

from infer.config import get_settings
from infer.rules.gst_rules import (
    DEMO_NEW_SUPPLIER_REASON,
    demo_new_suppliers_allowed,
    validate_blocked_categories,
    validate_gstin_format,
    validate_mock_gstr_2b,
)
from infer.schemas.invoice import InvoiceCandidate, LineItem


def make_invoice(
    gstin: str | None = "27AAAAA0000A1Z5",
    description: str = "Office stationery bundle",
) -> InvoiceCandidate:
    return InvoiceCandidate(
        supplier_name="Sharma Traders & Co.",
        supplier_gstin=gstin,
        invoice_number="DEMO-001",
        currency="INR",
        subtotal=Decimal(1000),
        tax_amount=Decimal(180),
        total_amount=Decimal(1180),
        line_items=[
            LineItem(
                description=description,
                quantity=Decimal(2),
                unit_price=Decimal(500),
                tax_rate=Decimal(18),
                hsn_code="4820",
                confidence=0.95,
            )
        ],
        confidence=0.95,
        source="sie",
    )


def test_valid_gstin_format_passes():
    result = validate_gstin_format(make_invoice())

    assert result.status == "pass"


def test_invalid_gstin_format_is_held():
    result = validate_gstin_format(make_invoice(gstin="INVALID"))

    assert result.status == "hold"
    assert "invalid" in result.reason


def test_missing_gstin_is_held():
    result = validate_gstin_format(make_invoice(gstin=None))

    assert result.status == "hold"
    assert "missing" in result.reason


def test_gstin_missing_from_mock_2b_is_held():
    result = validate_mock_gstr_2b(
        make_invoice(gstin="27BBBBB0000B1Z5")
    )

    assert result.status == "hold"
    assert "mock GSTR-2B" in result.reason


def test_demo_vendor_gstins_pass_format_and_split_on_2b():
    patil = make_invoice(gstin="27AAJFP4821K1Z9")
    joshi = make_invoice(gstin="27AAEFJ2058P1Z6")

    assert validate_gstin_format(patil).status == "pass"
    assert validate_gstin_format(joshi).status == "pass"
    assert validate_mock_gstr_2b(patil).status == "pass"
    assert validate_mock_gstr_2b(joshi).status == "hold"


def test_invalid_gstin_is_held_even_when_demo_new_supplier_is_enabled():
    result = validate_mock_gstr_2b(
        make_invoice(gstin="NOT-A-GSTIN"),
        demo_allow_new_suppliers=True,
    )
    assert result.status == "hold"
    assert "invalid" in result.reason.lower()


def test_seeded_gstin_still_passes_with_demo_new_supplier_enabled():
    result = validate_mock_gstr_2b(
        make_invoice(gstin="27AAJFP4821K1Z9"),
        demo_allow_new_suppliers=True,
    )
    assert result.status == "pass"
    assert result.reason == "Supplier invoice is present in the mock GSTR-2B dataset."


def test_new_valid_gstin_passes_with_demo_reason():
    result = validate_mock_gstr_2b(
        make_invoice(gstin="27AAKPK1234K1Z5"),
        demo_allow_new_suppliers=True,
    )
    assert result.status == "pass"
    assert result.reason == DEMO_NEW_SUPPLIER_REASON
    assert "Demo mode" in result.reason
    assert "live GSTR-2B verification is not connected" in result.reason


def test_new_valid_gstin_is_held_when_demo_bypass_is_disabled():
    result = validate_mock_gstr_2b(
        make_invoice(gstin="27AAKPK1234K1Z5"),
        demo_allow_new_suppliers=False,
    )
    assert result.status == "hold"
    assert "not present in the mock GSTR-2B" in result.reason


def test_demo_new_supplier_flag_is_ignored_outside_demo_environments(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "demo_allow_new_suppliers", True)
    monkeypatch.setattr(settings, "app_env", "production")
    assert demo_new_suppliers_allowed() is False

    monkeypatch.setattr(settings, "app_env", "local")
    assert demo_new_suppliers_allowed() is True

    monkeypatch.setattr(settings, "demo_allow_new_suppliers", False)
    assert demo_new_suppliers_allowed() is False


def test_blocked_category_is_held():
    result = validate_blocked_categories(
        make_invoice(description="Personal expense reimbursement")
    )

    assert result.status == "hold"
    assert "blocked category" in result.reason


def test_normal_category_passes():
    result = validate_blocked_categories(make_invoice())

    assert result.status == "pass"
