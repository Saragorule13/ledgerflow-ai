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
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from xml.sax.saxutils import escape

from infer.schemas.invoice import InvoiceCandidate
from infer.tally.gst import state_name
from infer.tally.mapping import LedgerMapping, tax_ledger_name

CENT = Decimal("0.01")
MAX_ROUND_OFF = Decimal("1.00")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class LedgerLine:
    ledger: str
    amount: Decimal  # positive = credit, negative = debit (Tally convention)
    role: str  # supplier, purchase, cgst, sgst, igst, round_off
    is_party: bool = False

    @property
    def is_deemed_positive(self) -> bool:
        return self.amount < 0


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

    def balance(self) -> Decimal:
        return sum((line.amount for line in self.lines), Decimal(0))


class VoucherBuildError(ValueError):
    """The invoice cannot be turned into a balanced voucher."""


def _rate_text(rate: Decimal) -> str:
    return f"{rate.normalize():f}"


def build_voucher_plan(invoice: InvoiceCandidate, mapping: LedgerMapping, run_id: str) -> VoucherPlan:
    if not mapping.company_gstin.value:
        raise VoucherBuildError("Company GSTIN is not configured.")
    supplier_state_code = (invoice.supplier_gstin or "")[:2]
    company_state_code = mapping.company_gstin.value[:2]
    intra_state = supplier_state_code == company_state_code

    lines: list[LedgerLine] = []
    tax_by_rate: dict[Decimal, Decimal] = {}
    purchase_total = Decimal(0)
    for item in invoice.line_items:
        amount = money(item.quantity * item.unit_price)
        purchase_total += amount
        lines.append(LedgerLine(mapping.purchase_ledger.value, -amount, "purchase"))
        if item.tax_rate > 0:
            tax_by_rate[item.tax_rate] = tax_by_rate.get(item.tax_rate, Decimal(0)) + amount * item.tax_rate / Decimal(100)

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

    total = money(invoice.total_amount)
    debits = purchase_total + money(invoice.tax_amount)
    round_off = total - debits
    if round_off:
        if abs(round_off) > MAX_ROUND_OFF:
            raise VoucherBuildError(f"Total {total} differs from subtotal plus tax ({debits}) by more than ₹1.")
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

    plan = VoucherPlan(
        voucher_type=mapping.voucher_type.value,
        voucher_date=invoice.invoice_date,
        supplier_ledger=mapping.supplier_ledger.value,
        supplier_gstin=invoice.supplier_gstin or "",
        supplier_state=state_name(supplier_state_code) or "",
        place_of_supply=state_name(company_state_code) or "",
        reference=invoice.invoice_number,
        narration=narration,
        company_name=mapping.company_name.value,
        tax_mode="intra_state" if intra_state else "inter_state",
        lines=lines,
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


def to_xml(plan: VoucherPlan, invoice: InvoiceCandidate, run_id: str) -> str:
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

    items_comment = _comment(
        "\n".join(
            f"       {index}. {item.description} | HSN {item.hsn_code or 'n/a'} | qty {item.quantity.normalize():f} | rate {money(item.unit_price)} | GST {_rate_text(item.tax_rate)}%"
            for index, item in enumerate(invoice.line_items, start=1)
        )
    )
    company = f"\n      <STATICVARIABLES>{tag('SVCURRENTCOMPANY', plan.company_name)}</STATICVARIABLES>" if plan.company_name else ""
    date_text = plan.voucher_date.strftime("%Y%m%d")

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!--
  Generated by LedgerFlow TallyPrime Export.
  LedgerFlow run: {_comment(run_id)}
  Source invoice: {_comment(invoice.invoice_number)} from {_comment(invoice.supplier_name)}
  Subtotal {money(invoice.subtotal)} | Tax {money(invoice.tax_amount)} | Total {money(invoice.total_amount)} {_comment(invoice.currency)}
  Line items:
{items_comment}
  Import in TallyPrime: Alt+O (Import) > Transactions. Every ledger named
  below must already exist in the company.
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
    <VOUCHER VCHTYPE="{escape(plan.voucher_type)}" ACTION="Create" OBJVIEW="Invoice Voucher View">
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
    </VOUCHER>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>
"""


def to_json(plan: VoucherPlan, invoice: InvoiceCandidate, run_id: str) -> str:
    static_variables = [{"name": "svVchImportFormat", "value": "JSONEx"}]
    if plan.company_name:
        static_variables.append({"name": "svCurrentCompany", "value": plan.company_name})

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
    body = {
        "_ledgerflow": {
            "note": "Experimental TallyPrime 7.0+ native JSON. Send with headers tallyrequest: Import, type: Data, id: Vouchers. XML is recommended.",
            "run_id": run_id,
            "source_invoice": invoice.invoice_number,
        },
        "static_variables": static_variables,
        "tallymessage": [voucher],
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


def generate_export(invoice: InvoiceCandidate, mapping: LedgerMapping, run_id: str, export_format: str) -> GeneratedExport:
    plan = build_voucher_plan(invoice, mapping, run_id)
    if export_format == "xml":
        content, mime, extension = to_xml(plan, invoice, run_id), "application/xml", "xml"
    elif export_format == "json":
        content, mime, extension = to_json(plan, invoice, run_id), "application/json", "json"
    else:
        raise VoucherBuildError(f"Unsupported format: {export_format}")
    encoded = content.encode("utf-8")
    summary = {
        "run_id": run_id,
        "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date.isoformat(),
        "supplier_name": invoice.supplier_name,
        "supplier_gstin": invoice.supplier_gstin,
        "currency": invoice.currency,
        "subtotal": f"{money(invoice.subtotal):.2f}",
        "tax_amount": f"{money(invoice.tax_amount):.2f}",
        "total_amount": f"{money(invoice.total_amount):.2f}",
        "voucher_type": plan.voucher_type,
        "tax_mode": plan.tax_mode,
        "company_name": plan.company_name,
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
        "mapping": mapping.as_dict(),
        "defaults_used": mapping.defaults_used(),
        "experimental": export_format == "json",
    }
    return GeneratedExport(
        format=export_format,
        file_name=f"ledgerflow_{safe_file_part(invoice.invoice_number)}.{extension}",
        mime_type=mime,
        content=content,
        size_bytes=len(encoded),
        sha256=hashlib.sha256(encoded).hexdigest(),
        summary=summary,
    )
