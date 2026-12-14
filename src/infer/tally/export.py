"""Build a TallyPrime purchase voucher from an approved LedgerFlow invoice.

Format follows the TallyPrime developer documentation:

* XML: ENVELOPE / HEADER (VERSION 1, TALLYREQUEST Import, TYPE Data,
  ID Vouchers) / BODY / DATA / TALLYMESSAGE / VOUCHER, as in the official
  "Sample XML" page (https://help.tallysolutions.com/sample-xml/).
* The voucher is an *Accounting Invoice*: PERSISTEDVIEW "Invoice Voucher
  View" with ISINVOICE Yes and ledger entries only, so the accountant does
  not need stock items for every line. Line details (description, HSN,
  quantity, rate, GST) go in the narration.
* Sign convention: credits have ISDEEMEDPOSITIVE No and a positive amount;
  debits have ISDEEMEDPOSITIVE Yes and a negative amount. For a purchase the
  supplier is credited with the total and purchase and input tax ledgers are
  debited. Entries always sum to zero.
* JSON (TallyPrime 7.0+, "native JSON"): same voucher in lower-case keys
  with a ``metadata`` object, wrapped in the documented request body with
  ``svVchImportFormat = JSONEx``. Marked experimental: verify on your
  TallyPrime release before relying on it. XML is the recommended format.

Nothing here decides *whether* an invoice may be exported; that is
``eligibility.check_export_eligibility``.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from xml.sax.saxutils import escape

from infer.schemas.invoice import InvoiceCandidate
from infer.tally.gst import state_name
from infer.tally.mapping import LedgerMapping, tax_ledger_name
from infer.tally.stock_items import item_key

CENT = Decimal("0.01")
MAX_ROUND_OFF = Decimal("1.00")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class LedgerLine:
    ledger: str
    amount: Decimal  # positive = credit, negative = debit (Tally convention)
    role: str  # supplier, purchase, cgst, sgst, igst, cess, discount, freight, other_charges, round_off
    is_party: bool = False

    @property
    def is_deemed_positive(self) -> bool:
        return self.amount < 0


@dataclass
class InventoryLine:
    stock_item: str
    godown: str
    unit: str
    quantity: Decimal
    rate: Decimal
    amount: Decimal  # negative = debit (Tally convention)
    ledger: str
    hsn_code: str | None = None


@dataclass
class VoucherPlan:
    voucher_type: str
    voucher_date: date
    supplier_ledger: str
    supplier_gstin: str
    supplier_state: str
    place_of_supply: str
    reference: str
    narration: str
    company_name: str | None
    tax_mode: str  # intra_state or inter_state
    lines: list[LedgerLine] = field(default_factory=list)
    inventory_mode: bool = False
    inventory_lines: list[InventoryLine] = field(default_factory=list)

    def balance(self) -> Decimal:
        return sum((line.amount for line in self.lines), Decimal(0)) + sum(
            (line.amount for line in self.inventory_lines), Decimal(0)
        )


class VoucherBuildError(ValueError):
    """The invoice cannot be turned into a balanced voucher."""


def _rate_text(rate: Decimal) -> str:
    return f"{rate.normalize():f}"


def build_voucher_plan(
    invoice: InvoiceCandidate,
    mapping: LedgerMapping,
    run_id: str,
    stock_items: dict[str, dict] | None = None,
) -> VoucherPlan:
    if not mapping.company_gstin.value:
        raise VoucherBuildError("Company GSTIN is not configured.")
    supplier_state_code = (invoice.supplier_gstin or "")[:2]
    company_state_code = mapping.company_gstin.value[:2]
    intra_state = supplier_state_code == company_state_code

    discount = money(invoice.discount_amount)
    freight = money(invoice.freight_amount)
    other_charges = money(invoice.other_charges_amount)
    cess = money(invoice.cess_amount)

    stock_items = stock_items or {}
    line_stock = {
        item.description: stock_items.get(item_key(item.description))
        for item in invoice.line_items
    }
    inventory_mode = bool(invoice.line_items) and all(line_stock.values())

    lines: list[LedgerLine] = []
    inventory_lines: list[InventoryLine] = []
    tax_by_rate: dict[Decimal, Decimal] = {}
    gross_amounts = [
        money(item.quantity * item.unit_price) for item in invoice.line_items
    ]
    purchase_total = sum(gross_amounts, Decimal(0))
    discount_remaining = discount
    for index, (item, amount) in enumerate(zip(invoice.line_items, gross_amounts)):
        # A discount reduces the taxable value; stock and the purchase ledger
        # still carry the gross amount, with the discount shown separately.
        if index == len(invoice.line_items) - 1:
            line_discount = min(discount_remaining, amount)
        elif purchase_total:
            line_discount = money(discount * amount / purchase_total)
        else:
            line_discount = Decimal(0)
        discount_remaining -= line_discount
        taxable = amount - line_discount

        stock = line_stock.get(item.description)
        if inventory_mode:
            unit = str((stock or {}).get("unit") or "Nos").strip() or "Nos"
            inventory_lines.append(
                InventoryLine(
                    stock_item=str(stock.get("stock_item_name")),
                    godown=str(stock.get("godown") or "Main Location"),
                    unit=unit,
                    quantity=item.quantity,
                    rate=item.unit_price,
                    amount=-amount,
                    ledger=mapping.purchase_ledger.value,
                    hsn_code=item.hsn_code or (stock.get("hsn_code") or None),
                )
            )
        else:
            lines.append(LedgerLine(mapping.purchase_ledger.value, -amount, "purchase"))
        if item.tax_rate > 0:
            tax_by_rate[item.tax_rate] = tax_by_rate.get(item.tax_rate, Decimal(0)) + taxable * item.tax_rate / Decimal(100)

    if discount:
        lines.append(LedgerLine(mapping.discount_ledger.value, discount, "discount"))
    if freight:
        lines.append(LedgerLine(mapping.freight_ledger.value, -freight, "freight"))
    if other_charges:
        lines.append(
            LedgerLine(
                mapping.other_charges_ledger.value,
                -other_charges,
                "other_charges",
            )
        )

    # Allocate tax per rate, then make the components add up to the invoice's
    # tax amount exactly (differences come only from per-rate rounding).
    tax_lines: list[LedgerLine] = []
    for rate, raw_tax in sorted(tax_by_rate.items()):
        tax = money(raw_tax)
        if intra_state:
            half_rate = rate / 2
            cgst = money(tax / 2)
            sgst = tax - cgst
            tax_lines.append(LedgerLine(tax_ledger_name(mapping.cgst_ledger.value, half_rate), -cgst, "cgst"))
            tax_lines.append(LedgerLine(tax_ledger_name(mapping.sgst_ledger.value, half_rate), -sgst, "sgst"))
        else:
            tax_lines.append(LedgerLine(tax_ledger_name(mapping.igst_ledger.value, rate), -tax, "igst"))
    computed_tax = -sum((line.amount for line in tax_lines), Decimal(0))
    tax_gap = money(invoice.tax_amount) - computed_tax
    if tax_gap and tax_lines:
        if abs(tax_gap) > CENT * len(tax_lines):
            raise VoucherBuildError(f"Tax by line rates ({computed_tax}) does not match the invoice tax ({invoice.tax_amount}).")
        tax_lines[-1].amount -= tax_gap
    lines.extend(tax_lines)
    if cess:
        lines.append(LedgerLine(mapping.cess_ledger.value, -cess, "cess"))

    total = money(invoice.total_amount)
    debits = (
        purchase_total
        + money(invoice.tax_amount)
        + cess
        + freight
        + other_charges
    )
    expected_total = debits - discount
    round_off = total - expected_total
    if round_off:
        if abs(round_off) > MAX_ROUND_OFF:
            raise VoucherBuildError(f"Total {total} differs from subtotal, charges, discount, tax and cess ({expected_total}) by more than ₹1.")
        lines.append(LedgerLine(mapping.round_off_ledger.value, -round_off, "round_off"))

    lines.insert(0, LedgerLine(mapping.supplier_ledger.value, total, "supplier", is_party=True))

    item_notes = "; ".join(
        f"{index}) {item.description} | HSN {item.hsn_code or 'n/a'} | {item.quantity.normalize():f} x {money(item.unit_price)} | GST {_rate_text(item.tax_rate)}%"
        for index, item in enumerate(invoice.line_items, start=1)
    )
    narration = (
        f"LedgerFlow run {run_id}. Supplier invoice {invoice.invoice_number} dated "
        f"{invoice.invoice_date.isoformat()}. Items: {item_notes}"
    )
    if discount or freight or other_charges or cess:
        narration += (
            f" Components: discount {discount}, freight {freight}, "
            f"other charges {other_charges}, cess {cess}."
        )

    place_of_supply = invoice.place_of_supply or ""
    if place_of_supply:
        code = place_of_supply[:2]
        if code.isdigit():
            place_of_supply = state_name(code) or place_of_supply
    else:
        place_of_supply = state_name(company_state_code) or ""

    plan = VoucherPlan(
        voucher_type=mapping.voucher_type.value,
        voucher_date=invoice.invoice_date,
        supplier_ledger=mapping.supplier_ledger.value,
        supplier_gstin=invoice.supplier_gstin or "",
        supplier_state=state_name(supplier_state_code) or "",
        place_of_supply=place_of_supply,
        reference=invoice.invoice_number,
        narration=narration,
        company_name=mapping.company_name.value,
        tax_mode="intra_state" if intra_state else "inter_state",
        lines=lines,
        inventory_mode=inventory_mode,
        inventory_lines=inventory_lines,
    )
    if plan.balance() != 0:
        raise VoucherBuildError(f"Voucher does not balance (difference {plan.balance()}).")
    return plan


# --- serialisers ---------------------------------------------------------------


def _yes(flag: bool) -> str:
    return "Yes" if flag else "No"


def _comment(value: str) -> str:
    """Text inside an XML comment: no entity escaping, and "--" is not allowed."""
    text = str(value)
    while "--" in text:
        text = text.replace("--", "-")
    return text


def _inventory_xml(line: InventoryLine) -> str:
    def tag(name: str, value) -> str:
        return f"<{name}>{escape(str(value))}</{name}>"

    quantity = f"{line.quantity.normalize():f} {line.unit}"
    rate = f"{money(line.rate):.2f}/{line.unit}"
    amount = f"{line.amount:.2f}"
    parts = [
        tag("STOCKITEMNAME", line.stock_item),
        tag("ISDEEMEDPOSITIVE", _yes(line.amount < 0)),
        tag("RATE", rate),
        tag("AMOUNT", amount),
        tag("ACTUALQTY", quantity),
        tag("BILLEDQTY", quantity),
    ]
    if line.hsn_code:
        parts.append(tag("HSNCODE", line.hsn_code))
    parts.append(
        "<BATCHALLOCATIONS.LIST>"
        + tag("GODOWNNAME", line.godown)
        + tag("BATCHNAME", "Primary Batch")
        + tag("AMOUNT", amount)
        + tag("ACTUALQTY", quantity)
        + tag("BILLEDQTY", quantity)
        + "</BATCHALLOCATIONS.LIST>"
    )
    parts.append(
        "<ACCOUNTINGALLOCATIONS.LIST>"
        + tag("LEDGERNAME", line.ledger)
        + tag("ISDEEMEDPOSITIVE", _yes(line.amount < 0))
        + tag("AMOUNT", amount)
        + "</ACCOUNTINGALLOCATIONS.LIST>"
    )
    return (
        "      <ALLINVENTORYENTRIES.LIST>\n        "
        + "\n        ".join(parts)
        + "\n      </ALLINVENTORYENTRIES.LIST>"
    )


def voucher_xml(plan: VoucherPlan, invoice: InvoiceCandidate) -> str:
    def tag(name: str, value) -> str:
        return f"<{name}>{escape(str(value))}</{name}>"

    entries = []
    for line in plan.lines:
        parts = [
            tag("LEDGERNAME", line.ledger),
            tag("ISDEEMEDPOSITIVE", _yes(line.is_deemed_positive)),
            tag("ISPARTYLEDGER", _yes(line.is_party)),
        ]
        if line.is_party:
            parts.append(tag("ISLASTDEEMEDPOSITIVE", _yes(line.is_deemed_positive)))
        parts.append(tag("AMOUNT", f"{line.amount:.2f}"))
        if line.is_party:
            parts.append(
                "<BILLALLOCATIONS.LIST>"
                + tag("NAME", plan.reference)
                + tag("BILLTYPE", "New Ref")
                + tag("AMOUNT", f"{line.amount:.2f}")
                + "</BILLALLOCATIONS.LIST>"
            )
        entries.append("      <LEDGERENTRIES.LIST>\n        " + "\n        ".join(parts) + "\n      </LEDGERENTRIES.LIST>")

    date_text = plan.voucher_date.strftime("%Y%m%d")
    inventory_entries = "\n".join(_inventory_xml(line) for line in plan.inventory_lines)

    return f"""    <VOUCHER VCHTYPE="{escape(plan.voucher_type)}" ACTION="Create" OBJVIEW="Invoice Voucher View">
      {tag("DATE", date_text)}
      {tag("REFERENCEDATE", date_text)}
      {tag("VOUCHERTYPENAME", plan.voucher_type)}
      {tag("REFERENCE", plan.reference)}
      {tag("PARTYLEDGERNAME", plan.supplier_ledger)}
      {tag("PARTYNAME", plan.supplier_ledger)}
      {tag("PARTYGSTIN", plan.supplier_gstin)}
      {tag("STATENAME", plan.supplier_state)}
      {tag("COUNTRYOFRESIDENCE", "India")}
      {tag("PLACEOFSUPPLY", plan.place_of_supply)}
      {tag("PERSISTEDVIEW", "Invoice Voucher View")}
      {tag("ISINVOICE", "Yes")}
      {tag("NARRATION", plan.narration)}
{chr(10).join(entries)}
{inventory_entries}
    </VOUCHER>"""


def to_xml(plan: VoucherPlan, invoice: InvoiceCandidate, run_id: str) -> str:
    def tag(name: str, value) -> str:
        return f"<{name}>{escape(str(value))}</{name}>"

    items_comment = _comment(
        "\n".join(
            f"       {index}. {item.description} | HSN {item.hsn_code or 'n/a'} | qty {item.quantity.normalize():f} | rate {money(item.unit_price)} | GST {_rate_text(item.tax_rate)}%"
            for index, item in enumerate(invoice.line_items, start=1)
        )
    )
    company = f"\n      <STATICVARIABLES>{tag('SVCURRENTCOMPANY', plan.company_name)}</STATICVARIABLES>" if plan.company_name else ""
    mode_note = (
        "Inventory voucher: Tally will update stock for the items below."
        if plan.inventory_mode
        else "Accounting voucher: line items are in the narration only (no stock update)."
    )

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!--
  Generated by LedgerFlow TallyPrime Export.
  LedgerFlow run: {_comment(run_id)}
  Source invoice: {_comment(invoice.invoice_number)} from {_comment(invoice.supplier_name)}
  Subtotal {money(invoice.subtotal)} | Tax {money(invoice.tax_amount)} | Total {money(invoice.total_amount)} {_comment(invoice.currency)}
  Mode: {mode_note}
  Line items:
{items_comment}
  Import in TallyPrime: Alt+O (Import) > Transactions. Every ledger named
  below must already exist in the company. For inventory vouchers, the stock
  items below must exist too (import the companion masters file first).
-->
<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Import</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Vouchers</ID>
  </HEADER>
  <BODY>
    <DESC>{company}
    </DESC>
    <DATA>
      <TALLYMESSAGE>
{voucher_xml(plan, invoice)}
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>
"""


def to_xml_batch(
    entries: list[tuple[VoucherPlan, InvoiceCandidate]],
    run_ids: list[str],
) -> str:
    def tag(name: str, value) -> str:
        return f"<{name}>{escape(str(value))}</{name}>"

    vouchers = "\n".join(voucher_xml(plan, invoice) for plan, invoice in entries)
    company_name = next(
        (plan.company_name for plan, _ in entries if plan.company_name), None
    )
    company = f"\n      <STATICVARIABLES>{tag('SVCURRENTCOMPANY', company_name)}</STATICVARIABLES>" if company_name else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!--
  Generated by LedgerFlow TallyPrime Batch Export.
  Vouchers: {len(entries)}
  LedgerFlow runs: {_comment(", ".join(run_ids))}
  Import the companion masters first (Alt+O > Masters), then
  Alt+O (Import) > Transactions. Every ledger and stock item named below
  must exist in the company.
-->
<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Import</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Vouchers</ID>
  </HEADER>
  <BODY>
    <DESC>{company}
    </DESC>
    <DATA>
      <TALLYMESSAGE>
{vouchers}
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>
"""


def voucher_json(plan: VoucherPlan, invoice: InvoiceCandidate) -> dict:
    def entry(line: LedgerLine) -> dict:
        data = {
            "ledgername": line.ledger,
            "isdeemedpositive": line.is_deemed_positive,
            "ispartyledger": line.is_party,
            "amount": f"{line.amount:.2f}",
        }
        if line.is_party:
            data["billallocations"] = [{"name": plan.reference, "billtype": "New Ref", "amount": f"{line.amount:.2f}"}]
        return data

    def inventory_entry(line: InventoryLine) -> dict:
        quantity = f"{line.quantity.normalize():f} {line.unit}"
        amount = f"{line.amount:.2f}"
        return {
            "stockitemname": line.stock_item,
            "isdeemedpositive": line.amount < 0,
            "rate": f"{money(line.rate):.2f}/{line.unit}",
            "amount": amount,
            "actualqty": quantity,
            "billedqty": quantity,
            "hsncode": line.hsn_code,
            "batchallocations": [
                {
                    "godownname": line.godown,
                    "batchname": "Primary Batch",
                    "amount": amount,
                    "actualqty": quantity,
                    "billedqty": quantity,
                }
            ],
            "accountingallocations": [
                {
                    "ledgername": line.ledger,
                    "isdeemedpositive": line.amount < 0,
                    "amount": amount,
                }
            ],
        }

    voucher = {
        "metadata": {"type": "Voucher", "action": "Create", "vchtype": plan.voucher_type, "objview": "Invoice Voucher View"},
        "date": plan.voucher_date.strftime("%Y%m%d"),
        "referencedate": plan.voucher_date.strftime("%Y%m%d"),
        "vouchertypename": plan.voucher_type,
        "reference": plan.reference,
        "partyledgername": plan.supplier_ledger,
        "partyname": plan.supplier_ledger,
        "partygstin": plan.supplier_gstin,
        "statename": plan.supplier_state,
        "countryofresidence": "India",
        "placeofsupply": plan.place_of_supply,
        "persistedview": "Invoice Voucher View",
        "isinvoice": True,
        "narration": plan.narration,
        "ledgerentries": [entry(line) for line in plan.lines],
    }
    if plan.inventory_lines:
        voucher["inventoryentries"] = [
            inventory_entry(line) for line in plan.inventory_lines
        ]
    return voucher


def to_json(plan: VoucherPlan, invoice: InvoiceCandidate, run_id: str) -> str:
    static_variables = [{"name": "svVchImportFormat", "value": "JSONEx"}]
    if plan.company_name:
        static_variables.append({"name": "svCurrentCompany", "value": plan.company_name})

    body = {
        "_ledgerflow": {
            "note": "Experimental TallyPrime 7.0+ native JSON. Send with headers tallyrequest: Import, type: Data, id: Vouchers. XML is recommended.",
            "run_id": run_id,
            "source_invoice": invoice.invoice_number,
        },
        "static_variables": static_variables,
        "tallymessage": [voucher_json(plan, invoice)],
    }
    return json.dumps(body, indent=2, ensure_ascii=False) + "\n"


def to_json_batch(
    entries: list[tuple[VoucherPlan, InvoiceCandidate]],
    run_ids: list[str],
) -> str:
    company_name = next(
        (plan.company_name for plan, _ in entries if plan.company_name), None
    )
    static_variables = [{"name": "svVchImportFormat", "value": "JSONEx"}]
    if company_name:
        static_variables.append({"name": "svCurrentCompany", "value": company_name})
    body = {
        "_ledgerflow": {
            "note": "Experimental TallyPrime 7.0+ native JSON batch. Send with headers tallyrequest: Import, type: Data, id: Vouchers. XML is recommended.",
            "run_ids": run_ids,
            "vouchers": len(entries),
        },
        "static_variables": static_variables,
        "tallymessage": [voucher_json(plan, invoice) for plan, invoice in entries],
    }
    return json.dumps(body, indent=2, ensure_ascii=False) + "\n"


@dataclass
class GeneratedExport:
    format: str
    file_name: str
    mime_type: str
    content: str
    size_bytes: int
    sha256: str
    summary: dict


def safe_file_part(value: str) -> str:
    cleaned = "".join(character if character.isalnum() or character in "-_" else "-" for character in value)
    return cleaned.strip("-") or "invoice"


def generate_export_for_plan(
    plan: VoucherPlan,
    invoice: InvoiceCandidate,
    run_id: str,
    export_format: str,
    file_tag: str | None = None,
    extra_summary: dict | None = None,
    mapping: LedgerMapping | None = None,
) -> GeneratedExport:
    if export_format == "xml":
        content, mime, extension = to_xml(plan, invoice, run_id), "application/xml", "xml"
    elif export_format == "json":
        content, mime, extension = to_json(plan, invoice, run_id), "application/json", "json"
    else:
        raise VoucherBuildError(f"Unsupported format: {export_format}")
    encoded = content.encode("utf-8")
    inventory_items = [
        {
            "description": item.description,
            "stock_item_name": line.stock_item,
            "unit": line.unit,
            "godown": line.godown,
            "quantity": f"{line.quantity.normalize():f}",
            "amount": f"{line.amount:.2f}",
        }
        for item, line in zip(invoice.line_items, plan.inventory_lines)
    ]
    summary = {
        "run_id": run_id,
        "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date.isoformat(),
        "supplier_name": invoice.supplier_name,
        "supplier_gstin": invoice.supplier_gstin,
        "currency": invoice.currency,
        "subtotal": f"{money(invoice.subtotal):.2f}",
        "discount_amount": f"{money(invoice.discount_amount):.2f}",
        "freight_amount": f"{money(invoice.freight_amount):.2f}",
        "other_charges_amount": f"{money(invoice.other_charges_amount):.2f}",
        "cess_amount": f"{money(invoice.cess_amount):.2f}",
        "tax_amount": f"{money(invoice.tax_amount):.2f}",
        "total_amount": f"{money(invoice.total_amount):.2f}",
        "place_of_supply": plan.place_of_supply,
        "reverse_charge": invoice.reverse_charge,
        "voucher_type": plan.voucher_type,
        "tax_mode": plan.tax_mode,
        "company_name": plan.company_name,
        "inventory_mode": plan.inventory_mode,
        "inventory_items": inventory_items,
        "unmapped_items": (
            []
            if plan.inventory_mode
            else [item.description for item in invoice.line_items]
        ),
        "ledger_entries": [
            {"ledger": line.ledger, "role": line.role, "debit": f"{-line.amount:.2f}" if line.amount < 0 else None, "credit": f"{line.amount:.2f}" if line.amount > 0 else None}
            for line in plan.lines
        ],
        "line_items": [
            {
                "description": item.description,
                "hsn_code": item.hsn_code,
                "quantity": f"{item.quantity.normalize():f}",
                "unit_price": f"{money(item.unit_price):.2f}",
                "tax_rate": _rate_text(item.tax_rate),
                "amount": f"{money(item.quantity * item.unit_price):.2f}",
            }
            for item in invoice.line_items
        ],
        **(extra_summary or {}),
        "mapping": mapping.as_dict() if mapping else {},
        "defaults_used": mapping.defaults_used() if mapping else [],
        "experimental": export_format == "json",
    }
    suffix = f"_{file_tag}" if file_tag else ""
    return GeneratedExport(
        format=export_format,
        file_name=f"ledgerflow_{safe_file_part(invoice.invoice_number)}{suffix}.{extension}",
        mime_type=mime,
        content=content,
        size_bytes=len(encoded),
        sha256=hashlib.sha256(encoded).hexdigest(),
        summary=summary,
    )


def generate_export(
    invoice: InvoiceCandidate,
    mapping: LedgerMapping,
    run_id: str,
    export_format: str,
    stock_items: dict[str, dict] | None = None,
) -> GeneratedExport:
    plan = build_voucher_plan(invoice, mapping, run_id, stock_items)
    return generate_export_for_plan(
        plan, invoice, run_id, export_format, mapping=mapping
    )


@dataclass
class GeneratedBatchExport:
    format: str
    file_name: str
    mime_type: str
    content: str
    size_bytes: int
    sha256: str
    run_ids: list[str]
    summary: dict


def generate_batch_export(
    entries: list[tuple[VoucherPlan, InvoiceCandidate]],
    export_format: str,
    run_ids: list[str],
) -> GeneratedBatchExport:
    if not entries:
        raise VoucherBuildError("No eligible vouchers in this batch.")
    if export_format == "xml":
        content, mime, extension = to_xml_batch(entries, run_ids), "application/xml", "xml"
    elif export_format == "json":
        content, mime, extension = to_json_batch(entries, run_ids), "application/json", "json"
    else:
        raise VoucherBuildError(f"Unsupported format: {export_format}")
    encoded = content.encode("utf-8")
    exports = [
        {
            "run_id": run_id,
            "invoice_number": invoice.invoice_number,
            "invoice_date": invoice.invoice_date.isoformat(),
            "supplier_name": invoice.supplier_name,
            "total_amount": f"{money(invoice.total_amount):.2f}",
            "voucher_type": plan.voucher_type,
            "inventory_mode": plan.inventory_mode,
        }
        for (plan, invoice), run_id in zip(entries, run_ids)
    ]
    summary = {
        "vouchers": len(entries),
        "run_ids": run_ids,
        "total_amount": f"{money(sum((invoice.total_amount for _, invoice in entries), Decimal(0))):.2f}",
        "tax_amount": f"{money(sum((invoice.tax_amount for _, invoice in entries), Decimal(0))):.2f}",
        "inventory_vouchers": sum(1 for plan, _ in entries if plan.inventory_mode),
        "experimental": export_format == "json",
        "exports": exports,
    }
    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    return GeneratedBatchExport(
        format=export_format,
        file_name=f"ledgerflow_batch_{timestamp}.{extension}",
        mime_type=mime,
        content=content,
        size_bytes=len(encoded),
        sha256=hashlib.sha256(encoded).hexdigest(),
        run_ids=run_ids,
        summary=summary,
    )
