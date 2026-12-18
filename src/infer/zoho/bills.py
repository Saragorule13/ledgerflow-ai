"""Build a Zoho Books Bill payload from an approved LedgerFlow invoice."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from infer.schemas.invoice import InvoiceCandidate
from infer.zoho.errors import ZohoValidationError
from infer.zoho.mapping import rate_key, tax_for_rate, zoho_place_of_supply

CENT = Decimal("0.01")
MAX_ROUND_OFF = Decimal("1.00")
RATE_QUANT = Decimal("0.000001")


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


class BillBuildError(ZohoValidationError):
    pass


def _component_line(
    name: str,
    amount: Decimal,
    account_id: str | None,
    account_label: str,
) -> dict:
    if not account_id:
        raise BillBuildError(
            f"The invoice has {account_label} but no Zoho Books account is mapped for it. "
            "Set it in Settings → Zoho Books."
        )
    return {
        "name": name,
        "description": name,
        "account_id": account_id,
        "quantity": 1,
        "rate": float(_money(amount)),
        "item_order": 1,
    }


def build_bill_payload(
    invoice: InvoiceCandidate,
    *,
    run_id: str,
    vendor_id: str,
    zoho_settings: dict,
    company_gstin: str | None = None,
    due_date: date | None = None,
    demo_non_gst: bool = False,
) -> tuple[dict, dict]:
    """Return (payload, preview_summary). Raises BillBuildError when exact mapping is impossible."""
    purchase_account_id = str(zoho_settings.get("purchase_account_id") or "").strip()
    if not purchase_account_id:
        raise BillBuildError(
            "No Zoho Books purchase account is mapped. Set it in Settings → Zoho Books."
        )
    tax_map = zoho_settings.get("tax_map") or {}

    subtotal_raw = sum(
        (item.quantity * item.unit_price for item in invoice.line_items),
        Decimal(0),
    )
    discount = _money(invoice.discount_amount)
    freight = _money(invoice.freight_amount)
    other_charges = _money(invoice.other_charges_amount)
    cess = _money(invoice.cess_amount)
    tax_total = _money(invoice.tax_amount)
    total = _money(invoice.total_amount)

    lines: list[dict] = []
    discount_remaining = discount
    for index, item in enumerate(invoice.line_items):
        gross = item.quantity * item.unit_price
        if index == len(invoice.line_items) - 1:
            line_discount = min(discount_remaining, gross)
        elif subtotal_raw:
            line_discount = discount * gross / subtotal_raw
        else:
            line_discount = Decimal(0)
        discount_remaining -= line_discount
        taxable = gross - line_discount
        unit_rate = (taxable / item.quantity) if item.quantity else Decimal(0)
        line: dict = {
            "name": item.description[:100] or "Item",
            "description": item.description,
            "account_id": purchase_account_id,
            "quantity": float(item.quantity),
            "rate": float(unit_rate.quantize(RATE_QUANT, rounding=ROUND_HALF_UP)),
            "item_order": index + 1,
        }
        if item.hsn_code and not demo_non_gst:
            line["hsn_or_sac"] = item.hsn_code
        if item.tax_rate > 0 and not demo_non_gst:
            tax = tax_for_rate(tax_map, item.tax_rate)
            if not tax:
                raise BillBuildError(
                    f"No Zoho Books tax is mapped for GST rate {rate_key(item.tax_rate)}%. "
                    "Set it in Settings → Zoho Books."
                )
            line["tax_id"] = tax["tax_id"]
        lines.append(line)

    if freight:
        lines.append(
            _component_line(
                "Freight",
                freight,
                str(zoho_settings.get("freight_account_id") or "").strip() or None,
                "freight charges",
            )
        )
    if other_charges:
        lines.append(
            _component_line(
                "Other charges",
                other_charges,
                str(zoho_settings.get("other_charges_account_id") or "").strip() or None,
                "other charges",
            )
        )
    if cess:
        lines.append(
            _component_line(
                "CESS",
                cess,
                str(zoho_settings.get("cess_account_id") or "").strip() or None,
                "CESS",
            )
        )
    if demo_non_gst and tax_total:
        lines.append(
            {
                "name": "GST (demo - non-GST Zoho org)",
                "description": (
                    "GST from the supplier invoice; recorded as a non-tax demo "
                    "line because this Zoho Books organization has GST disabled."
                ),
                "account_id": purchase_account_id,
                "quantity": 1,
                "rate": float(tax_total),
                "item_order": len(lines) + 1,
            }
        )

    expected_total = (
        _money(subtotal_raw)
        - discount
        + freight
        + other_charges
        + tax_total
        + cess
    )
    round_off = _money(total - expected_total)
    if abs(round_off) > MAX_ROUND_OFF:
        raise BillBuildError(
            f"Invoice total differs from subtotal, discount, charges, tax and CESS "
            f"by {round_off}; Zoho Books can only represent a round-off of up to ₹1."
        )

    if demo_non_gst:
        place_of_supply = str(invoice.place_of_supply or "") or "Demo (non-GST org)"
    else:
        place_of_supply = zoho_place_of_supply(
            invoice.place_of_supply,
            company_gstin or zoho_settings.get("company_gstin"),
        )
        if not place_of_supply:
            raise BillBuildError(
                "Place of supply could not be mapped to a Zoho Books state code. "
                "Set the company GSTIN in Settings → Zoho Books."
            )

    payload: dict = {
        "vendor_id": vendor_id,
        "bill_number": invoice.invoice_number,
        "reference_number": invoice.invoice_number,
        "date": invoice.invoice_date.isoformat(),
        "line_items": lines,
        "notes": (
            f"Imported from LedgerFlow run {run_id}. "
            f"Supplier invoice {invoice.invoice_number}."
            + (
                " Demo mode: non-GST Zoho organization; GST is a non-tax line."
                if demo_non_gst
                else ""
            )
        ),
    }
    if not demo_non_gst:
        payload["place_of_supply"] = place_of_supply
    if due_date:
        payload["due_date"] = due_date.isoformat()
    if invoice.supplier_gstin and not demo_non_gst:
        payload["gst_treatment"] = "business_gst"
    if round_off:
        payload["adjustment"] = float(round_off)
        payload["adjustment_description"] = "Round off"
    rates = {rate_key(item.tax_rate) for item in invoice.line_items if item.tax_rate > 0}
    if len(rates) > 1:
        payload["is_item_level_tax_calc"] = True

    preview = {
        "bill_number": invoice.invoice_number,
        "reference_number": invoice.invoice_number,
        "date": invoice.invoice_date.isoformat(),
        "due_date": due_date.isoformat() if due_date else None,
        "vendor_id": vendor_id,
        "place_of_supply": place_of_supply,
        "line_count": len(lines),
        "subtotal": f"{_money(invoice.subtotal):.2f}",
        "discount": f"{discount:.2f}",
        "freight": f"{freight:.2f}",
        "other_charges": f"{other_charges:.2f}",
        "cess": f"{cess:.2f}",
        "tax_total": f"{tax_total:.2f}",
        "round_off": f"{round_off:.2f}",
        "total": f"{total:.2f}",
        "tax_rate_keys": sorted(rates),
        "demo_non_gst": demo_non_gst,
    }
    return payload, preview
