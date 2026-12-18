"""Load a run, check it, and generate or store a TallyPrime export."""

from datetime import date

import psycopg
from pydantic import ValidationError

from infer.adapters.sie_pii import redact_text
from infer.database import (
    batch_exports_for_run,
    create_tally_batch_export,
    create_tally_export,
    get_approval_run_detail,
    get_payment,
    get_tally_settings,
    get_tally_supplier_ledger,
    get_vendor_payment,
    list_approval_runs,
    list_tally_exports,
    list_tally_exports_by_source,
    list_tally_stock_items,
)
from infer.schemas.invoice import InvoiceCandidate
from infer.tally.debit_notes import generate_debit_note
from infer.tally.eligibility import Eligibility, check_export_eligibility
from infer.tally.export import (
    GeneratedExport,
    VoucherBuildError,
    build_voucher_plan,
    generate_batch_export,
    generate_export,
)
from infer.tally.mapping import LedgerMapping, resolve_mapping, supplier_key
from infer.tally.masters import MastersDocument, generate_masters
from infer.tally.payments import (
    check_payment_eligibility,
    check_vendor_payment_eligibility,
    generate_payment_export,
    generate_vendor_payment_export,
)
from infer.tally.stock_items import resolve_stock_items

FORMATS = {"xml", "json"}


class ExportNotFound(LookupError):
    pass


class ExportBlocked(ValueError):
    def __init__(self, eligibility: Eligibility):
        super().__init__("; ".join(eligibility.blockers))
        self.eligibility = eligibility


class ExportAlreadyExists(ValueError):
    def __init__(self, exports: list[dict]):
        super().__init__("This invoice was already exported to TallyPrime.")
        self.exports = exports


class MastersUnavailable(ValueError):
    """The run cannot produce a masters file (incomplete candidate or mapping)."""


class BatchExportEmpty(ValueError):
    def __init__(self, skipped: list[dict]):
        super().__init__("No eligible invoices in this batch.")
        self.skipped = skipped


class PaymentExportNotFound(LookupError):
    pass


class VendorPaymentExportNotFound(LookupError):
    pass


def _mapping_for_vendor_payment(payment: dict) -> LedgerMapping:
    supplier_name = str(payment.get("supplier_name") or "")
    supplier = (
        get_tally_supplier_ledger(supplier_key(supplier_name))
        if supplier_name
        else None
    )
    return resolve_mapping(get_tally_settings(), supplier, supplier_name)


def _mapping_for_payment(payment: dict) -> LedgerMapping:
    payer_name = payment.get("payer_name") or ""
    supplier = get_tally_supplier_ledger(supplier_key(payer_name)) if payer_name else None
    return resolve_mapping(get_tally_settings(), supplier, payer_name)


def _mapping_for(run: dict) -> LedgerMapping:
    supplier_name = (run.get("candidate") or {}).get("supplier_name") or ""
    supplier = get_tally_supplier_ledger(supplier_key(supplier_name)) if supplier_name else None
    return resolve_mapping(get_tally_settings(), supplier, supplier_name)


def _stock_items_for(run: dict) -> dict[str, dict]:
    supplier_name = (run.get("candidate") or {}).get("supplier_name") or ""
    key = supplier_key(supplier_name) if supplier_name else ""
    try:
        rows = list_tally_stock_items()
    except psycopg.Error:
        # Inventory mapping is an enhancement; accounting vouchers still work.
        return {}
    return resolve_stock_items(rows, key)


def _inventory_warning(generated: GeneratedExport) -> str | None:
    unmapped = generated.summary.get("unmapped_items") or []
    if not unmapped:
        return None
    return (
        f"Inventory not updated: no Tally stock item is mapped for {len(unmapped)} line(s). "
        "Map them in Settings → TallyPrime for an inventory voucher."
    )


def _already_exported(run_id: str) -> tuple[list[dict], list[dict]]:
    """Previously stored individual and batch exports that contain this run."""
    individual: list[dict] = []
    batches: list[dict] = []
    try:
        individual = list_tally_exports(run_id)
    except psycopg.Error:
        pass
    try:
        batches = batch_exports_for_run(run_id)
    except psycopg.Error:
        pass
    return individual, batches


def preview_export(run_id: str, export_format: str = "xml") -> dict:
    """Eligibility and the would-be voucher, without storing anything."""
    run = get_approval_run_detail(run_id)
    if run is None:
        raise ExportNotFound(run_id)
    mapping = _mapping_for(run)
    eligibility = check_export_eligibility(run, mapping)
    result = {
        "run_id": run_id,
        "format": export_format,
        **eligibility.as_dict(),
        "mapping": mapping.as_dict(),
        "preview": None,
    }
    if eligibility.eligible:
        generated = generate_export(
            eligibility.invoice, mapping, run_id, export_format, _stock_items_for(run)
        )
        result["preview"] = {
            "file_name": generated.file_name,
            "size_bytes": generated.size_bytes,
            "summary": generated.summary,
        }
        warning = _inventory_warning(generated)
        if warning:
            result["warnings"] = [*result["warnings"], warning]
    return result


def create_export(run_id: str, export_format: str = "xml", force: bool = False) -> dict:
    run = get_approval_run_detail(run_id)
    if run is None:
        raise ExportNotFound(run_id)
    if not force:
        individual, batches = _already_exported(run_id)
        if individual or batches:
            raise ExportAlreadyExists([*individual, *batches])
    mapping = _mapping_for(run)
    eligibility = check_export_eligibility(run, mapping)
    if not eligibility.eligible:
        raise ExportBlocked(eligibility)
    generated: GeneratedExport = generate_export(
        eligibility.invoice, mapping, run_id, export_format, _stock_items_for(run)
    )
    record = create_tally_export(run_id, generated)
    warnings = list(eligibility.warnings)
    warning = _inventory_warning(generated)
    if warning:
        warnings.append(warning)
    return record | {"warnings": warnings}


def build_masters(run_id: str) -> MastersDocument:
    """Create the companion ledgers/stock items file for a run."""
    run = get_approval_run_detail(run_id)
    if run is None:
        raise ExportNotFound(run_id)
    mapping = _mapping_for(run)
    try:
        invoice = InvoiceCandidate.model_validate(run.get("candidate") or {})
    except ValidationError as error:
        raise MastersUnavailable(
            "The extracted invoice is incomplete; masters need supplier, invoice number, date and line items."
        ) from error
    if not invoice.line_items:
        raise MastersUnavailable(
            "The invoice has no line items; there are no ledgers or stock items to create."
        )
    if not mapping.company_gstin.value:
        raise MastersUnavailable(
            "Company GSTIN is not configured. Set it in Settings → TallyPrime first."
        )
    try:
        plan = build_voucher_plan(invoice, mapping, run_id, _stock_items_for(run))
    except VoucherBuildError as error:
        raise MastersUnavailable(str(error)) from error
    return generate_masters(plan, invoice)


def _invoice_date(run: dict) -> date | None:
    value = (run.get("candidate") or {}).get("invoice_date")
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _batch_already_exported(run_id: str) -> dict | None:
    individual, batches = _already_exported(run_id)
    if individual:
        return individual[0]
    if batches:
        return batches[0]
    return None


def create_batch_export(
    run_ids: list[str] | None = None,
    since: date | None = None,
    until: date | None = None,
    export_format: str = "xml",
    limit: int = 100,
    force: bool = False,
) -> dict:
    """Generate one import file for many approved vouchers.

    Ineligible invoices are skipped with a per-invoice reason, never silently.
    """
    if export_format not in FORMATS:
        raise ValueError(f"Unsupported format: {export_format}")

    skipped: list[dict] = []
    details: list[dict] = []
    if run_ids:
        for run_id in run_ids:
            run = get_approval_run_detail(run_id)
            if run is None:
                skipped.append({"run_id": run_id, "reason": "Unknown run."})
            else:
                details.append(run)
    else:
        for item in list_approval_runs(status="posted", limit=limit):
            run = get_approval_run_detail(item["run_id"])
            if run is not None:
                details.append(run)

    entries: list[tuple] = []
    selected_ids: list[str] = []
    exported: list[dict] = []
    for run in details:
        run_id = run.get("run_id")
        invoice_date = _invoice_date(run)
        candidate = run.get("candidate") or {}

        if since is not None and (invoice_date is None or invoice_date < since):
            skipped.append({"run_id": run_id, "reason": "Invoice date is before the requested range."})
            continue
        if until is not None and (invoice_date is None or invoice_date > until):
            skipped.append({"run_id": run_id, "reason": "Invoice date is after the requested range."})
            continue
        if not force:
            existing = _batch_already_exported(run_id)
            if existing is not None:
                skipped.append(
                    {
                        "run_id": run_id,
                        "invoice_number": candidate.get("invoice_number"),
                        "reason": "Already exported. Pass force to include it again.",
                        "export_id": existing.get("export_id"),
                        "batch_export_id": existing.get("batch_export_id"),
                    }
                )
                continue

        mapping = _mapping_for(run)
        eligibility = check_export_eligibility(run, mapping)
        if not eligibility.eligible:
            skipped.append(
                {
                    "run_id": run_id,
                    "invoice_number": candidate.get("invoice_number"),
                    "reason": "; ".join(eligibility.blockers),
                }
            )
            continue

        try:
            plan = build_voucher_plan(
                eligibility.invoice, mapping, run_id, _stock_items_for(run)
            )
        except VoucherBuildError as error:
            skipped.append(
                {
                    "run_id": run_id,
                    "invoice_number": candidate.get("invoice_number"),
                    "reason": str(error),
                }
            )
            continue

        entries.append((plan, eligibility.invoice))
        selected_ids.append(run_id)
        exported.append(
            {
                "run_id": run_id,
                "invoice_number": eligibility.invoice.invoice_number,
                "invoice_date": eligibility.invoice.invoice_date.isoformat(),
                "supplier_name": eligibility.invoice.supplier_name,
                "total_amount": f"{eligibility.invoice.total_amount:.2f}",
                "voucher_type": plan.voucher_type,
                "inventory_mode": plan.inventory_mode,
                "warnings": eligibility.warnings,
            }
        )

    if not entries:
        raise BatchExportEmpty(skipped)

    generated = generate_batch_export(entries, export_format, selected_ids)
    record = create_tally_batch_export(generated, skipped)
    warnings = [
        "Some selected invoices were skipped; see `skipped` for the reasons."
    ] if skipped else []
    return record | {
        "exported": exported,
        "skipped": skipped,
        "warnings": warnings,
    }


class DebitNoteBlocked(ValueError):
    def __init__(self, blockers: list[str]):
        super().__init__("; ".join(blockers))
        self.blockers = blockers


def _validate_format(export_format: str) -> None:
    if export_format not in FORMATS:
        raise ValueError(f"Unsupported format: {export_format}")


def _source_exports(source_type: str, source_id: str) -> list[dict]:
    try:
        return list_tally_exports_by_source(source_type, source_id)
    except psycopg.Error:
        return []


def preview_payment_export(payment_id: int, export_format: str = "xml") -> dict:
    _validate_format(export_format)
    payment = get_payment(payment_id)
    if payment is None:
        raise PaymentExportNotFound(f"Unknown payment: {payment_id}")
    mapping = _mapping_for_payment(payment)
    eligibility = check_payment_eligibility(payment, mapping)
    preview = None
    if eligibility.eligible:
        generated = generate_payment_export(payment, mapping, export_format)
        preview = {
            "file_name": generated.file_name,
            "size_bytes": generated.size_bytes,
            "sha256": generated.sha256,
            "summary": generated.summary,
        }
    return {
        "payment_id": payment_id,
        "format": export_format,
        "eligible": eligibility.eligible,
        "blockers": eligibility.blockers,
        "warnings": eligibility.warnings,
        "mapping": mapping.as_dict(),
        "preview": preview,
    }


def export_payment(
    payment_id: int, export_format: str = "xml", force: bool = False
) -> dict:
    _validate_format(export_format)
    payment = get_payment(payment_id)
    if payment is None:
        raise PaymentExportNotFound(f"Unknown payment: {payment_id}")
    if not force:
        existing = _source_exports("payment", str(payment_id))
        if existing:
            raise ExportAlreadyExists(existing[0])
    mapping = _mapping_for_payment(payment)
    eligibility = check_payment_eligibility(payment, mapping)
    if not eligibility.eligible:
        raise ExportBlocked(eligibility)
    generated = generate_payment_export(payment, mapping, export_format)
    record = create_tally_export(
        None, generated, source_type="payment", source_id=str(payment_id)
    )
    return record | {"warnings": eligibility.warnings}


def preview_vendor_payment_export(
    vendor_payment_id: int, export_format: str = "xml"
) -> dict:
    _validate_format(export_format)
    payment = get_vendor_payment(vendor_payment_id)
    if payment is None:
        raise VendorPaymentExportNotFound(
            f"Unknown vendor payment: {vendor_payment_id}"
        )
    mapping = _mapping_for_vendor_payment(payment)
    eligibility = check_vendor_payment_eligibility(payment, mapping)
    preview = None
    if eligibility.eligible:
        generated = generate_vendor_payment_export(payment, mapping, export_format)
        preview = {
            "file_name": generated.file_name,
            "size_bytes": generated.size_bytes,
            "sha256": generated.sha256,
            "summary": generated.summary,
        }
    return {
        "vendor_payment_id": vendor_payment_id,
        "format": export_format,
        "eligible": eligibility.eligible,
        "blockers": eligibility.blockers,
        "warnings": eligibility.warnings,
        "mapping": mapping.as_dict(),
        "preview": preview,
    }


def export_vendor_payment(
    vendor_payment_id: int, export_format: str = "xml", force: bool = False
) -> dict:
    _validate_format(export_format)
    payment = get_vendor_payment(vendor_payment_id)
    if payment is None:
        raise VendorPaymentExportNotFound(
            f"Unknown vendor payment: {vendor_payment_id}"
        )
    if not force:
        existing = _source_exports("vendor_payment", str(vendor_payment_id))
        if existing:
            raise ExportAlreadyExists(existing[0])
    mapping = _mapping_for_vendor_payment(payment)
    eligibility = check_vendor_payment_eligibility(payment, mapping)
    if not eligibility.eligible:
        raise ExportBlocked(eligibility)
    generated = generate_vendor_payment_export(payment, mapping, export_format)
    record = create_tally_export(
        None,
        generated,
        source_type="vendor_payment",
        source_id=str(vendor_payment_id),
    )
    return record | {"warnings": eligibility.warnings}


def _debit_note_document(
    run_id: str,
    reason: str,
    export_format: str,
    force: bool,
    store: bool,
) -> dict:
    _validate_format(export_format)
    run = get_approval_run_detail(run_id)
    if run is None:
        raise ExportNotFound(run_id)
    if store and not force:
        existing = _source_exports("debit_note", run_id)
        if existing:
            raise ExportAlreadyExists(existing[0])

    mapping = _mapping_for(run)
    eligibility = check_export_eligibility(run, mapping)
    if not eligibility.eligible:
        if not store:
            return {
                "run_id": run_id,
                "format": export_format,
                **eligibility.as_dict(),
                "mapping": mapping.as_dict(),
                "preview": None,
            }
        raise ExportBlocked(eligibility)

    try:
        plan = build_voucher_plan(
            eligibility.invoice, mapping, run_id, _stock_items_for(run)
        )
        clean_reason = redact_text(reason).strip() if store else reason.strip()
        generated = generate_debit_note(
            eligibility.invoice,
            plan,
            mapping,
            run_id,
            clean_reason,
            export_format,
        )
    except (VoucherBuildError, ValueError) as error:
        if not store:
            return {
                "run_id": run_id,
                "format": export_format,
                "eligible": False,
                "blockers": [str(error)],
                "warnings": eligibility.warnings,
                "mapping": mapping.as_dict(),
                "preview": None,
            }
        raise DebitNoteBlocked([str(error)]) from error

    if not store:
        return {
            "run_id": run_id,
            "format": export_format,
            "eligible": True,
            "blockers": [],
            "warnings": eligibility.warnings,
            "mapping": mapping.as_dict(),
            "preview": {
                "file_name": generated.file_name,
                "size_bytes": generated.size_bytes,
                "sha256": generated.sha256,
                "summary": generated.summary,
            },
        }

    record = create_tally_export(
        run_id, generated, source_type="debit_note", source_id=run_id
    )
    return record | {"warnings": eligibility.warnings}


def preview_debit_note(run_id: str, export_format: str = "xml") -> dict:
    return _debit_note_document(
        run_id, "Debit note preview", export_format, force=True, store=False
    )


def create_debit_note(
    run_id: str,
    reason: str,
    export_format: str = "xml",
    force: bool = False,
) -> dict:
    if len(reason.strip()) < 5:
        raise ValueError("Give a debit-note reason of at least 5 characters.")
    return _debit_note_document(run_id, reason, export_format, force, store=True)
