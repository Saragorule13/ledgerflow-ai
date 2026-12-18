"""TallyPrime Payment vouchers for matched UPI/bank payments.

A payment debits the configured bank ledger and credits the payer's ledger,
with the UTR as the reference and the matched invoice as an ``Agst Ref`` bill
allocation. Only matched/partial/overpaid payments are exportable.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from infer.tally.eligibility import DEFAULT_LABELS
from infer.tally.export import GeneratedExport, LedgerLine, money, safe_file_part
from infer.tally.mapping import LedgerMapping

PAYMENTABLE = {"matched", "partial", "overpaid"}


@dataclass
class PaymentEligibility:
    eligible: bool
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    payment: dict | None = None

    def as_dict(self) -> dict:
        return {
            "eligible": self.eligible,
            "blockers": self.blockers,
            "warnings": self.warnings,
        }


@dataclass
class PaymentPlan:
    voucher_type: str
    voucher_date: date
    party_ledger: str
    reference: str
    narration: str
    company_name: str | None
    bill_name: str
    bill_type: str
    lines: list[LedgerLine] = field(default_factory=list)
    bill_allocations: list[tuple[str, str, Decimal]] = field(default_factory=list)

    def balance(self) -> Decimal:
        return sum((line.amount for line in self.lines), Decimal(0))


def payment_date(payment: dict) -> date:
    return date.fromisoformat(str(payment["transaction_date"])[:10])


def build_payment_plan(payment: dict, mapping: LedgerMapping) -> PaymentPlan:
    amount = money(Decimal(str(payment["amount"])))
    invoice_number = payment.get("matched_invoice_number")
    bill_type = "Agst Ref" if invoice_number else "On Account"
    bill_name = str(invoice_number or payment["utr"])
    lines = [
        LedgerLine(mapping.bank_ledger.value, -amount, "bank"),
        LedgerLine(mapping.supplier_ledger.value, amount, "supplier", is_party=True),
    ]
    narration = (
        f"LedgerFlow payment {payment['utr']} to {payment['payer_name']}."
    )
    if invoice_number:
        narration += f" Against invoice {invoice_number}."
    if payment.get("narration"):
        narration += f" Bank narration: {payment['narration']}."
    plan = PaymentPlan(
        voucher_type="Payment",
        voucher_date=payment_date(payment),
        party_ledger=mapping.supplier_ledger.value,
        reference=str(payment["utr"]),
        narration=narration,
        company_name=mapping.company_name.value,
        bill_name=bill_name,
        bill_type=bill_type,
        lines=lines,
        bill_allocations=[(bill_name, bill_type, amount)],
    )
    if plan.balance() != 0:
        raise ValueError(f"Payment voucher does not balance ({plan.balance()}).")
    return plan


def check_payment_eligibility(
    payment: dict | None, mapping: LedgerMapping
) -> PaymentEligibility:
    if payment is None:
        return PaymentEligibility(False, ["The payment does not exist."], [], None)

    blockers: list[str] = []
    warnings: list[str] = []
    status = payment.get("match_status")
    if status not in PAYMENTABLE:
        blockers.append(
            f"Payment is {status}; only matched, partial, or overpaid payments can be exported."
        )
    try:
        amount = Decimal(str(payment.get("amount") or 0))
    except ValueError:
        amount = Decimal(0)
    if amount <= 0:
        blockers.append("Payment amount must be greater than zero.")
    if not payment.get("utr"):
        blockers.append("Payment UTR is missing.")
    if not mapping.supplier_ledger.value:
        blockers.append("No supplier ledger is mapped for this payer.")
    if not mapping.bank_ledger.value:
        blockers.append("Bank ledger is not configured for payment vouchers.")
    if status == "overpaid":
        warnings.append(
            "This payment is larger than the matched invoice; the full amount is allocated to that invoice. "
            "Reconcile or refund the excess separately."
        )
    warnings.extend(
        DEFAULT_LABELS[name] + " (default). Check it exists in TallyPrime."
        for name in mapping.defaults_used()
        if name in {"supplier_ledger", "bank_ledger"}
    )

    if not blockers:
        try:
            build_payment_plan(payment, mapping)
        except ValueError as error:
            blockers.append(str(error))
    return PaymentEligibility(
        eligible=not blockers,
        blockers=blockers,
        warnings=warnings,
        payment=payment if not blockers else None,
    )


def payment_to_xml(plan: PaymentPlan, payment: dict) -> str:
    def tag(name: str, value) -> str:
        return f"<{name}>{escape(str(value))}</{name}>"

    entries = []
    for line in plan.lines:
        parts = [
            tag("LEDGERNAME", line.ledger),
            tag("ISDEEMEDPOSITIVE", "Yes" if line.amount < 0 else "No"),
            tag("ISPARTYLEDGER", "Yes" if line.is_party else "No"),
        ]
        if line.is_party:
            parts.append(tag("ISLASTDEEMEDPOSITIVE", "Yes" if line.amount < 0 else "No"))
        parts.append(tag("AMOUNT", f"{line.amount:.2f}"))
        if line.is_party:
            allocations = plan.bill_allocations or [
                (plan.bill_name, plan.bill_type, line.amount)
            ]
            for name, bill_type, allocation_amount in allocations:
                parts.append(
                    "<BILLALLOCATIONS.LIST>"
                    + tag("NAME", name)
                    + tag("BILLTYPE", bill_type)
                    + tag("AMOUNT", f"{allocation_amount:.2f}")
                    + "</BILLALLOCATIONS.LIST>"
                )
        entries.append(
            "      <LEDGERENTRIES.LIST>\n        "
            + "\n        ".join(parts)
            + "\n      </LEDGERENTRIES.LIST>"
        )

    company = (
        f"\n      <STATICVARIABLES>{tag('SVCURRENTCOMPANY', plan.company_name)}</STATICVARIABLES>"
        if plan.company_name
        else ""
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!--
  Generated by LedgerFlow TallyPrime Export (Payment voucher).
  Payment: {escape(str(payment.get('utr') or payment.get('reference') or ''))} from {escape(str(payment.get('payer_name') or payment.get('supplier_name') or ''))}
  Amount {money(Decimal(str(payment['amount'])))} {escape(str(payment.get('matched_invoice_number') or 'On Account'))}
  Import in TallyPrime: Alt+O (Import) > Transactions. The bank and payer
  ledgers must already exist in the company.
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
    <VOUCHER VCHTYPE="Payment" ACTION="Create" OBJVIEW="Accounting Voucher View">
      {tag("DATE", plan.voucher_date.strftime("%Y%m%d"))}
      {tag("VOUCHERTYPENAME", plan.voucher_type)}
      {tag("REFERENCE", plan.reference)}
      {tag("PARTYLEDGERNAME", plan.party_ledger)}
      {tag("PERSISTEDVIEW", "Accounting Voucher View")}
      {tag("ISINVOICE", "No")}
      {tag("NARRATION", plan.narration)}
{chr(10).join(entries)}
    </VOUCHER>
      </TALLYMESSAGE>
    </DATA>
  </BODY>
</ENVELOPE>
"""


def payment_to_json(plan: PaymentPlan, payment: dict) -> str:
    entries = []
    for line in plan.lines:
        entry = {
            "ledgername": line.ledger,
            "isdeemedpositive": line.amount < 0,
            "ispartyledger": line.is_party,
            "amount": f"{line.amount:.2f}",
        }
        if line.is_party:
            allocations = plan.bill_allocations or [
                (plan.bill_name, plan.bill_type, line.amount)
            ]
            entry["billallocations"] = [
                {
                    "name": name,
                    "billtype": bill_type,
                    "amount": f"{allocation_amount:.2f}",
                }
                for name, bill_type, allocation_amount in allocations
            ]
        entries.append(entry)

    static_variables = [{"name": "svVchImportFormat", "value": "JSONEx"}]
    if plan.company_name:
        static_variables.append({"name": "svCurrentCompany", "value": plan.company_name})
    body = {
        "_ledgerflow": {
            "note": "Experimental TallyPrime 7.0+ native JSON. XML is recommended.",
            "payment_id": payment.get("payment_id") or payment.get("vendor_payment_id"),
            "utr": payment.get("utr") or payment.get("reference"),
        },
        "static_variables": static_variables,
        "tallymessage": [
            {
                "metadata": {
                    "type": "Voucher",
                    "action": "Create",
                    "vchtype": plan.voucher_type,
                    "objview": "Accounting Voucher View",
                },
                "date": plan.voucher_date.strftime("%Y%m%d"),
                "vouchertypename": plan.voucher_type,
                "reference": plan.reference,
                "partyledgername": plan.party_ledger,
                "persistedview": "Accounting Voucher View",
                "isinvoice": False,
                "narration": plan.narration,
                "ledgerentries": entries,
            }
        ],
    }
    return json.dumps(body, indent=2, ensure_ascii=False) + "\n"


def payment_date_of(payment: dict) -> date:
    return date.fromisoformat(str(payment.get("transaction_date") or payment.get("payment_date"))[:10])


def build_vendor_payment_plan(payment: dict, mapping: LedgerMapping) -> PaymentPlan:
    amount = money(Decimal(str(payment["amount"])))
    mode = str(payment.get("mode") or "bank").lower()
    if mode == "cash":
        funding_ledger, funding_role = mapping.cash_ledger.value, "cash"
    else:
        funding_ledger, funding_role = mapping.bank_ledger.value, "bank"

    allocations: list[tuple[str, str, Decimal]] = []
    allocated = Decimal(0)
    for item in payment.get("allocations") or []:
        allocation_amount = money(Decimal(str(item["amount"])))
        if allocation_amount <= 0:
            continue
        allocated += allocation_amount
        allocations.append(
            (
                str(item.get("invoice_number") or payment.get("reference") or "On Account"),
                "Agst Ref",
                -allocation_amount,
            )
        )
    remainder = amount - allocated
    if remainder > 0:
        allocations.append(
            (
                str(payment.get("reference") or "On Account"),
                "On Account",
                -remainder,
            )
        )

    lines = [
        LedgerLine(mapping.supplier_ledger.value, -amount, "supplier", is_party=True),
        LedgerLine(funding_ledger, amount, funding_role),
    ]
    narration = (
        f"LedgerFlow vendor payment {payment.get('reference') or payment.get('vendor_payment_id')} "
        f"to {payment['supplier_name']} via {mode.upper()}."
    )
    if payment.get("narration"):
        narration += f" {payment['narration']}."
    plan = PaymentPlan(
        voucher_type="Payment",
        voucher_date=payment_date_of(payment),
        party_ledger=mapping.supplier_ledger.value,
        reference=str(payment.get("reference") or f"VP-{payment['vendor_payment_id']}"),
        narration=narration,
        company_name=mapping.company_name.value,
        bill_name=allocations[0][0] if allocations else str(payment.get("reference") or "On Account"),
        bill_type=allocations[0][1] if allocations else "On Account",
        lines=lines,
        bill_allocations=allocations,
    )
    if plan.balance() != 0:
        raise ValueError(f"Vendor payment voucher does not balance ({plan.balance()}).")
    return plan


def check_vendor_payment_eligibility(
    payment: dict | None, mapping: LedgerMapping
) -> PaymentEligibility:
    if payment is None:
        return PaymentEligibility(False, ["The vendor payment does not exist."], [], None)
    blockers: list[str] = []
    warnings: list[str] = []
    amount = Decimal(str(payment.get("amount") or 0))
    if amount <= 0:
        blockers.append("Payment amount must be greater than zero.")
    if not mapping.supplier_ledger.value:
        blockers.append("No supplier ledger is mapped for this vendor.")
    if str(payment.get("mode") or "bank").lower() == "cash":
        if not mapping.cash_ledger.value:
            blockers.append("Cash ledger is not configured for cash payments.")
    elif not mapping.bank_ledger.value:
        blockers.append("Bank ledger is not configured for payment vouchers.")
    warnings.extend(
        DEFAULT_LABELS[name] + " (default). Check it exists in TallyPrime."
        for name in mapping.defaults_used()
        if name in {"supplier_ledger", "bank_ledger", "cash_ledger"}
    )
    if not blockers:
        try:
            build_vendor_payment_plan(payment, mapping)
        except ValueError as error:
            blockers.append(str(error))
    return PaymentEligibility(
        eligible=not blockers,
        blockers=blockers,
        warnings=warnings,
        payment=payment if not blockers else None,
    )


def generate_vendor_payment_export(
    payment: dict,
    mapping: LedgerMapping,
    export_format: str,
) -> GeneratedExport:
    plan = build_vendor_payment_plan(payment, mapping)
    if export_format == "xml":
        content, mime, extension = payment_to_xml(plan, payment), "application/xml", "xml"
    elif export_format == "json":
        content, mime, extension = payment_to_json(plan, payment), "application/json", "json"
    else:
        raise ValueError(f"Unsupported format: {export_format}")
    encoded = content.encode("utf-8")
    amount = money(Decimal(str(payment["amount"])))
    allocations = payment.get("allocations") or []
    summary = {
        "run_id": f"vendor-payment-{payment['vendor_payment_id']}",
        "vendor_payment_id": payment["vendor_payment_id"],
        "payment_id": payment["vendor_payment_id"],
        "invoice_number": (
            allocations[0].get("invoice_number")
            if allocations
            else (payment.get("reference") or f"VENDOR-{payment['vendor_payment_id']}")
        ),
        "supplier_name": payment["supplier_name"],
        "payment_date": payment_date_of(payment).isoformat(),
        "amount": f"{amount:.2f}",
        "mode": payment.get("mode"),
        "reference": payment.get("reference"),
        "allocations": allocations,
        "voucher_type": plan.voucher_type,
        "bank_ledger": mapping.bank_ledger.value,
        "cash_ledger": mapping.cash_ledger.value,
        "party_ledger": plan.party_ledger,
        "on_account": payment.get("on_account"),
        "mapping": mapping.as_dict(),
        "defaults_used": mapping.defaults_used(),
        "experimental": export_format == "json",
    }
    return GeneratedExport(
        format=export_format,
        file_name=(
            f"ledgerflow_vendor_payment_"
            f"{safe_file_part(payment.get('reference') or payment['vendor_payment_id'])}.{extension}"
        ),
        mime_type=mime,
        content=content,
        size_bytes=len(encoded),
        sha256=hashlib.sha256(encoded).hexdigest(),
        summary=summary,
    )


def generate_payment_export(
    payment: dict,
    mapping: LedgerMapping,
    export_format: str,
) -> GeneratedExport:
    plan = build_payment_plan(payment, mapping)
    if export_format == "xml":
        content, mime, extension = payment_to_xml(plan, payment), "application/xml", "xml"
    elif export_format == "json":
        content, mime, extension = payment_to_json(plan, payment), "application/json", "json"
    else:
        raise ValueError(f"Unsupported format: {export_format}")
    encoded = content.encode("utf-8")
    amount = money(Decimal(str(payment["amount"])))
    summary = {
        "run_id": f"payment-{payment['payment_id']}",
        "payment_id": payment["payment_id"],
        "invoice_number": payment.get("matched_invoice_number") or payment["utr"],
        "utr": payment["utr"],
        "payer_name": payment["payer_name"],
        "payment_date": payment_date(payment).isoformat(),
        "amount": f"{amount:.2f}",
        "match_status": payment.get("match_status"),
        "matched_invoice_number": payment.get("matched_invoice_number"),
        "voucher_type": plan.voucher_type,
        "bank_ledger": mapping.bank_ledger.value,
        "party_ledger": plan.party_ledger,
        "bill_type": plan.bill_type,
        "mapping": mapping.as_dict(),
        "defaults_used": mapping.defaults_used(),
        "experimental": export_format == "json",
    }
    return GeneratedExport(
        format=export_format,
        file_name=f"ledgerflow_payment_{safe_file_part(payment['utr'])}.{extension}",
        mime_type=mime,
        content=content,
        size_bytes=len(encoded),
        sha256=hashlib.sha256(encoded).hexdigest(),
        summary=summary,
    )
