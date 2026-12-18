"""Who may be exported to TallyPrime.

An import-ready voucher is produced only for an invoice that a person has
explicitly approved and that LedgerFlow has posted to its own ledger. The
checks below re-run the deterministic rules at export time, so a stored
candidate that was edited or approved through an older code path is still
caught.
"""

from dataclasses import dataclass, field

from infer.export_readiness import check_invoice_readiness
from infer.schemas.invoice import InvoiceCandidate
from infer.tally.export import VoucherBuildError, build_voucher_plan
from infer.tally.gst import state_name
from infer.tally.mapping import LedgerMapping

DEFAULT_LABELS = {
    "supplier_ledger": "Supplier ledger uses the supplier name",
    "voucher_type": "Voucher type uses the default 'Purchase'",
    "purchase_ledger": "Purchase ledger uses the default 'Purchase'",
    "cgst_ledger": "CGST ledger uses the default 'CGST {rate}%'",
    "sgst_ledger": "SGST ledger uses the default 'SGST {rate}%'",
    "igst_ledger": "IGST ledger uses the default 'IGST {rate}%'",
    "round_off_ledger": "Round-off ledger uses the default 'Round Off'",
    "bank_ledger": "Bank ledger uses the default 'Bank Account'",
    "cash_ledger": "Cash ledger uses the default 'Cash'",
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
    readiness = check_invoice_readiness(
        run,
        invoice_date_message=(
            "Invoice date is missing; TallyPrime needs it as the voucher date."
        ),
    )
    blockers = list(readiness.blockers)
    warnings = list(readiness.warnings)
    invoice = readiness.invoice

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
