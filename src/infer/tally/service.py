"""Load a run, check it, and generate or store a TallyPrime export."""

from infer.database import (
    create_tally_export,
    get_approval_run_detail,
    get_tally_settings,
    get_tally_supplier_ledger,
)
from infer.tally.eligibility import Eligibility, check_export_eligibility
from infer.tally.export import GeneratedExport, generate_export
from infer.tally.mapping import LedgerMapping, resolve_mapping, supplier_key

FORMATS = {"xml", "json"}


class ExportNotFound(LookupError):
    pass


class ExportBlocked(ValueError):
    def __init__(self, eligibility: Eligibility):
        super().__init__("; ".join(eligibility.blockers))
        self.eligibility = eligibility


def _mapping_for(run: dict) -> LedgerMapping:
    supplier_name = (run.get("candidate") or {}).get("supplier_name") or ""
    supplier = get_tally_supplier_ledger(supplier_key(supplier_name)) if supplier_name else None
    return resolve_mapping(get_tally_settings(), supplier, supplier_name)


def preview_export(run_id: str, export_format: str = "xml") -> dict:
    """Eligibility and the would-be voucher, without storing anything."""
    run = get_approval_run_detail(run_id)
    if run is None:
        raise ExportNotFound(run_id)
    mapping = _mapping_for(run)
    eligibility = check_export_eligibility(run, mapping)
    preview = None
    if eligibility.eligible:
        generated = generate_export(eligibility.invoice, mapping, run_id, export_format)
        preview = {"file_name": generated.file_name, "size_bytes": generated.size_bytes, "summary": generated.summary}
    return {"run_id": run_id, "format": export_format, **eligibility.as_dict(), "mapping": mapping.as_dict(), "preview": preview}


def create_export(run_id: str, export_format: str = "xml") -> dict:
    run = get_approval_run_detail(run_id)
    if run is None:
        raise ExportNotFound(run_id)
    mapping = _mapping_for(run)
    eligibility = check_export_eligibility(run, mapping)
    if not eligibility.eligible:
        raise ExportBlocked(eligibility)
    generated: GeneratedExport = generate_export(eligibility.invoice, mapping, run_id, export_format)
    record = create_tally_export(run_id, generated)
    return record | {"warnings": eligibility.warnings}
