"""Who may be exported to TallyPrime.

An import-ready voucher is produced only for an invoice that a person has
explicitly approved and that LedgerFlow has posted to its own ledger. The
checks below re-run the deterministic rules at export time, so a stored
candidate that was edited or approved through an older code path is still
caught.
"""

from dataclasses import dataclass, field

from pydantic import ValidationError

from infer.rules.gst_rules import validate_gstin_format
from infer.rules.invoice_rules import validate_invoice_totals
from infer.schemas.invoice import InvoiceCandidate
from infer.tally.export import VoucherBuildError, build_voucher_plan
from infer.tally.gst import state_name
from infer.tally.mapping import LedgerMapping

PASSING = {"pass", "matched"}

STATUS_BLOCKERS = {
    "needs_approval": "The invoice has not been approved yet. Approve it first.",
    "held": "The invoice is held by validation rules. Override with a reason and approve it first.",
    "rejected": "The invoice was rejected and cannot be exported.",
    "archived": "The invoice was archived and cannot be exported.",
}

DEFAULT_LABELS = {
    "supplier_ledger": "Supplier ledger uses the supplier name",
    "voucher_type": "Voucher type uses the default 'Purchase'",
    "purchase_ledger": "Purchase ledger uses the default 'Purchase'",
    "cgst_ledger": "CGST ledger uses the default 'CGST {rate}%'",
    "sgst_ledger": "SGST ledger uses the default 'SGST {rate}%'",
    "igst_ledger": "IGST ledger uses the default 'IGST {rate}%'",
    "round_off_ledger": "Round-off ledger uses the default 'Round Off'",
    "bank_ledger": "Bank ledger uses the default 'Bank Account'",
    "discount_ledger": "Discount ledger uses the default 'Discount'",
    "freight_ledger": "Freight ledger uses the default 'Freight'",
    "other_charges_ledger": "Other charges ledger uses the default 'Other Charges'",
    "cess_ledger": "CESS ledger uses the default 'Cess'",
}


@dataclass
class Eligibility:
    eligible: bool
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    invoice: InvoiceCandidate | None = None

    def as_dict(self) -> dict:
        return {"eligible": self.eligible, "blockers": self.blockers, "warnings": self.warnings}


def check_export_eligibility(run: dict, mapping: LedgerMapping) -> Eligibility:
    blockers: list[str] = []
    warnings: list[str] = []

    # 1. Explicit human approval, and the LedgerFlow ledger row exists.
    status = run.get("status")
    if status != "posted":
        blockers.append(STATUS_BLOCKERS.get(status, f"The invoice is {status}; only approved invoices can be exported."))
    ledger = run.get("ledger_entry")
    if status == "posted":
        if ledger is None:
            blockers.append("The invoice is marked approved but has no ledger entry in LedgerFlow.")
        elif ledger.get("status") == "duplicate":
            blockers.append("The ledger entry is marked as a duplicate of an earlier invoice.")
        elif ledger.get("status") != "posted":
            blockers.append(f"The ledger entry is {ledger.get('status')}, not posted.")

    # 2. Rules at intake: duplicates never export; other holds need a recorded override.
    failures = [rule for rule in run.get("rule_results") or [] if rule.get("status") not in PASSING]
    if any(rule.get("rule_name") == "duplicate_invoice" for rule in failures):
        blockers.append("Duplicate detection held this invoice. Duplicates are never exported.")
    other_failures = [rule for rule in failures if rule.get("rule_name") != "duplicate_invoice"]
    overridden = any(event.get("event_type") == "invoice_hold_overridden" for event in run.get("audit_events") or [])
    if other_failures and not overridden:
        names = ", ".join(sorted({rule.get("rule_name") or "vendor match" for rule in other_failures}))
        blockers.append(f"Held checks ({names}) were never overridden with a recorded reason.")
    elif other_failures:
        warnings.append("Exported after an operator overrode failing checks. The reason is in the audit trail.")

    # 3. Required fields, checked on the raw record so the message is specific.
    candidate = run.get("candidate") or {}
    field_blockers = []
    if not (candidate.get("supplier_name") or "").strip():
        field_blockers.append("Supplier name is missing.")
    if not (candidate.get("invoice_number") or "").strip():
        field_blockers.append("Invoice number is missing.")
    if candidate.get("total_amount") in (None, ""):
        field_blockers.append("Invoice total is missing.")
    if not candidate.get("invoice_date"):
        field_blockers.append("Invoice date is missing; TallyPrime needs it as the voucher date.")
    if not candidate.get("line_items"):
        field_blockers.append("The invoice has no line items.")
    blockers.extend(field_blockers)

    invoice: InvoiceCandidate | None = None
    try:
        invoice = InvoiceCandidate.model_validate(candidate)
    except ValidationError as error:
        if not field_blockers:
            first = error.errors()[0]
            location = ".".join(str(part) for part in first.get("loc", ()))
            blockers.append(f"The extracted invoice is incomplete ({location}: {first.get('msg', 'invalid')}).")
    if field_blockers:
        invoice = None

    # 4. Deterministic rules, re-run now.
    if invoice is not None:
        totals = validate_invoice_totals(invoice)
        if totals.status != "pass":
            blockers.append(totals.reason)
        gstin = validate_gstin_format(invoice)
        if gstin.status != "pass":
            blockers.append(f"{gstin.reason} TallyPrime needs a valid supplier GSTIN to choose CGST/SGST or IGST.")
        elif state_name(invoice.supplier_gstin[:2]) is None:
            blockers.append(f"Supplier GSTIN state code {invoice.supplier_gstin[:2]} is not a valid GST state.")
        if invoice.currency.upper() != "INR":
            blockers.append(f"Currency {invoice.currency} is not supported; only INR invoices can be exported.")
        if invoice.reverse_charge:
            blockers.append(
                "Reverse-charge (RCM) invoice: LedgerFlow does not auto-post self-assessed RCM tax. "
                "Review the tax treatment and enter this voucher in TallyPrime manually."
            )

    # 5. Ledger mapping.
    if not mapping.company_gstin.value:
        blockers.append("Company GSTIN is not set. Reply SET UP TALLY to add it here in the chat (or use Settings → TallyPrime) so tax can be split into CGST/SGST or IGST.")
    elif state_name(mapping.company_gstin.value[:2]) is None:
        blockers.append("Company GSTIN has an invalid state code. Reply SET UP TALLY to correct it.")
    if not mapping.supplier_ledger.value:
        blockers.append("No supplier ledger is mapped for this supplier.")
    if not mapping.company_name.value:
        warnings.append("Company name is not set, so TallyPrime imports into whichever company is open.")
    invoice_ledgers = {
        "supplier_ledger",
        "voucher_type",
        "purchase_ledger",
        "cgst_ledger",
        "sgst_ledger",
        "igst_ledger",
        "round_off_ledger",
    }
    if invoice is not None:
        if invoice.discount_amount:
            invoice_ledgers.add("discount_ledger")
        if invoice.freight_amount:
            invoice_ledgers.add("freight_ledger")
        if invoice.other_charges_amount:
            invoice_ledgers.add("other_charges_ledger")
        if invoice.cess_amount:
            invoice_ledgers.add("cess_ledger")
        if invoice.freight_amount or invoice.other_charges_amount:
            warnings.append(
                "Freight and other charges are posted as separate non-taxable ledgers. "
                "If GST applies to them, add them as invoice lines or adjust the invoice tax."
            )
    warnings.extend(DEFAULT_LABELS[name] + " (default). Check it exists in TallyPrime." for name in mapping.defaults_used() if name in invoice_ledgers)

    # 5b. Per-rate tax ledgers need the rate placeholder, or every rate merges
    # into one ledger and the input-tax detail is lost.
    if invoice is not None:
        rates = {item.tax_rate for item in invoice.line_items if item.tax_rate > 0}
        if len(rates) > 1:
            for field_name, label in (
                ("cgst_ledger", "CGST"),
                ("sgst_ledger", "SGST"),
                ("igst_ledger", "IGST"),
            ):
                template = getattr(mapping, field_name).value or ""
                if "{rate}" not in template:
                    blockers.append(
                        f"{label} ledger '{template}' has no {{rate}} placeholder, but this invoice has {len(rates)} GST rates. "
                        f"Set a ledger such as 'Input {label} {{rate}}%' in Settings → TallyPrime."
                    )

    # 6. The voucher must balance.
    if not blockers and invoice is not None:
        try:
            build_voucher_plan(invoice, mapping, run.get("run_id", ""))
        except VoucherBuildError as error:
            blockers.append(str(error))

    return Eligibility(eligible=not blockers, blockers=blockers, warnings=warnings, invoice=invoice if not blockers else None)
