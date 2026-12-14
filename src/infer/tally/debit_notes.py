"""Debit Note vouchers: reverse an approved purchase invoice.

The voucher is the purchase plan with every sign inverted, so the supplier is
debited, purchase and input-tax ledgers are credited, and stock returns to the
godown. Tally requires all referenced ledgers/stock items to exist.
"""

from dataclasses import replace

from infer.schemas.invoice import InvoiceCandidate
from infer.tally.export import (
    GeneratedExport,
    VoucherPlan,
    generate_export_for_plan,
)
from infer.tally.mapping import LedgerMapping


def reverse_plan(plan: VoucherPlan, reason: str) -> VoucherPlan:
    lines = [replace(line, amount=-line.amount) for line in plan.lines]
    inventory_lines = [
        replace(line, amount=-line.amount) for line in plan.inventory_lines
    ]
    narration = (
        f"LedgerFlow debit note for {plan.reference}. Reason: {reason}. "
        f"{plan.narration}"
    )
    return VoucherPlan(
        voucher_type="Debit Note",
        voucher_date=plan.voucher_date,
        supplier_ledger=plan.supplier_ledger,
        supplier_gstin=plan.supplier_gstin,
        supplier_state=plan.supplier_state,
        place_of_supply=plan.place_of_supply,
        reference=plan.reference,
        narration=narration,
        company_name=plan.company_name,
        tax_mode=plan.tax_mode,
        lines=lines,
        inventory_mode=plan.inventory_mode,
        inventory_lines=inventory_lines,
    )


def generate_debit_note(
    invoice: InvoiceCandidate,
    plan: VoucherPlan,
    mapping: LedgerMapping,
    run_id: str,
    reason: str,
    export_format: str,
) -> GeneratedExport:
    reversed_plan = reverse_plan(plan, reason)
    if reversed_plan.balance() != 0:
        raise ValueError(
            f"Debit note does not balance ({reversed_plan.balance()})."
        )
    return generate_export_for_plan(
        reversed_plan,
        invoice,
        run_id,
        export_format,
        file_tag="debit_note",
        extra_summary={
            "debit_note": True,
            "reason": reason,
            "reversal_of": invoice.invoice_number,
        },
        mapping=mapping,
    )
