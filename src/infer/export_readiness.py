"""Target-independent checks for posting an approved invoice to an external ledger.

TallyPrime and Zoho Books both require an explicitly approved, posted,
non-duplicate invoice with valid fields, totals, GSTIN, currency, and no RCM
surprise. Target-specific mapping checks are added by each integration.
"""

from dataclasses import dataclass, field

from pydantic import ValidationError

from infer.rules.gst_rules import validate_gstin_format
from infer.rules.invoice_rules import validate_invoice_totals
from infer.schemas.invoice import InvoiceCandidate
from infer.tally.gst import state_name

PASSING = {"pass", "matched"}

STATUS_BLOCKERS = {
    "needs_approval": "The invoice has not been approved yet. Approve it first.",
    "held": "The invoice is held by validation rules. Override with a reason and approve it first.",
    "rejected": "The invoice was rejected and cannot be exported.",
    "archived": "The invoice was archived and cannot be exported.",
}


@dataclass
class InvoiceReadiness:
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    invoice: InvoiceCandidate | None = None


def check_invoice_readiness(
    run: dict,
    *,
    gstin_requirement: str = (
        "TallyPrime needs a valid supplier GSTIN to choose CGST/SGST or IGST."
    ),
    rcm_message: str = (
        "Reverse-charge (RCM) invoice: LedgerFlow does not auto-post "
        "self-assessed RCM tax. Review the tax treatment and enter this "
        "voucher in TallyPrime manually."
    ),
    invoice_date_message: str = "Invoice date is missing.",
) -> InvoiceReadiness:
    blockers: list[str] = []
    warnings: list[str] = []

    status = run.get("status")
    if status != "posted":
        blockers.append(
            STATUS_BLOCKERS.get(
                status,
                f"The invoice is {status}; only approved invoices can be exported.",
            )
        )
    ledger = run.get("ledger_entry")
    if status == "posted":
        if ledger is None:
            blockers.append(
                "The invoice is marked approved but has no ledger entry in LedgerFlow."
            )
        elif ledger.get("status") == "duplicate":
            blockers.append(
                "The ledger entry is marked as a duplicate of an earlier invoice."
            )
        elif ledger.get("status") != "posted":
            blockers.append(
                f"The ledger entry is {ledger.get('status')}, not posted."
            )

    failures = [
        rule
        for rule in run.get("rule_results") or []
        if rule.get("status") not in PASSING
    ]
    if any(rule.get("rule_name") == "duplicate_invoice" for rule in failures):
        blockers.append(
            "Duplicate detection held this invoice. Duplicates are never exported."
        )
    other_failures = [
        rule for rule in failures if rule.get("rule_name") != "duplicate_invoice"
    ]
    overridden = any(
        event.get("event_type") == "invoice_hold_overridden"
        for event in run.get("audit_events") or []
    )
    if other_failures and not overridden:
        names = ", ".join(
            sorted(
                {
                    rule.get("rule_name") or "vendor match"
                    for rule in other_failures
                }
            )
        )
        blockers.append(
            f"Held checks ({names}) were never overridden with a recorded reason."
        )
    elif other_failures:
        warnings.append(
            "Exported after an operator overrode failing checks. The reason is in the audit trail."
        )

    candidate = run.get("candidate") or {}
    field_blockers = []
    if not (candidate.get("supplier_name") or "").strip():
        field_blockers.append("Supplier name is missing.")
    if not (candidate.get("invoice_number") or "").strip():
        field_blockers.append("Invoice number is missing.")
    if candidate.get("total_amount") in (None, ""):
        field_blockers.append("Invoice total is missing.")
    if not candidate.get("invoice_date"):
        field_blockers.append(invoice_date_message)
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
            blockers.append(
                "The extracted invoice is incomplete "
                f"({location}: {first.get('msg', 'invalid')})."
            )
    if field_blockers:
        invoice = None

    if invoice is not None:
        totals = validate_invoice_totals(invoice)
        if totals.status != "pass":
            blockers.append(totals.reason)
        gstin = validate_gstin_format(invoice)
        if gstin.status != "pass":
            blockers.append(f"{gstin.reason} {gstin_requirement}")
        elif state_name(invoice.supplier_gstin[:2]) is None:
            blockers.append(
                f"Supplier GSTIN state code {invoice.supplier_gstin[:2]} is not a valid GST state."
            )
        if invoice.currency.upper() != "INR":
            blockers.append(
                f"Currency {invoice.currency} is not supported; only INR invoices can be exported."
            )
        if invoice.reverse_charge:
            blockers.append(rcm_message)

    return InvoiceReadiness(
        blockers=blockers,
        warnings=warnings,
        invoice=invoice,
    )
