from uuid import uuid4
from infer.adapters.pdf_renderer import render_pdf_pages
from fastapi import FastAPI, File, HTTPException, UploadFile
from infer.config import get_settings
from infer.database import (
    check_database,
    get_approval_run,
    get_pending_approval_runs,
    mark_approval_run_posted,
    mark_approval_run_rejected,
    save_approval_run,
)
from infer.graph.fake_invoice import build_candidate, post_to_ledger
from infer.adapters.file_upload import (
    UploadValidationError,
    store_upload,
)
from infer.adapters.fake_extractor import extract_invoice
from infer.adapters.sie_extractor import extract_invoice_with_sie
from infer.rules.invoice_rules import validate_invoice_totals
from infer.rules.confidence_rules import (
    validate_extraction_confidence,
)
from infer.rules.hsn_rules import validate_invoice_hsn
from infer.rules.gst_rules import (
    validate_blocked_categories,
    validate_gstin_format,
    validate_mock_gstr_2b,
)
from infer.database import (
    check_database,
    get_approval_run,
    get_party_names,
    get_pending_approval_runs,
    mark_approval_run_posted,
    mark_approval_run_rejected,
    save_approval_run,
)
from infer.rules.party_matching import match_party
from infer.rules.hsn_matching import validate_hsn_predictions
from infer.adapters.sie_hsn_reranker import (
    rerank_hsn_candidates,
)

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
)


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": settings.app_name,
        "status": "running",
    }


@app.get("/health")
def health() -> dict[str, str]:
    database_status = "ok" if check_database() else "unavailable"
    overall_status = "ok" if database_status == "ok" else "degraded"

    return {
        "status": overall_status,
        "database": database_status,
    }


@app.post("/runs/fake-invoice")
def create_fake_invoice_run() -> dict:
    run_id = str(uuid4())
    result = build_candidate({"run_id": run_id})
    save_approval_run(run_id, result["candidate"])

    return {
        "run_id": run_id,
        "status": result.get("status"),
        "candidate": result.get("candidate"),
        "next_action": f"/runs/{run_id}/approve",
    }


@app.post("/runs/{run_id}/approve")
def approve_fake_invoice(run_id: str) -> dict:
    approval_run = get_approval_run(run_id)
    if approval_run is None:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")
    if approval_run["status"] != "needs_approval":
        raise HTTPException(
            status_code=409,
            detail=f"Run is already {approval_run['status']}",
        )

    post_to_ledger(
        {
            "run_id": run_id,
            "candidate": approval_run["candidate"],
        }
    )
    mark_approval_run_posted(run_id)

    return {
        "run_id": run_id,
        "status": "posted",
        "candidate": approval_run["candidate"],
    }


@app.post("/runs/{run_id}/reject")
def reject_fake_invoice(run_id: str) -> dict:
    approval_run = get_approval_run(run_id)
    if approval_run is None:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")
    if approval_run["status"] != "needs_approval":
        raise HTTPException(
            status_code=409,
            detail=f"Run is already {approval_run['status']}",
        )

    try:
        mark_approval_run_rejected(run_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    return {
        "run_id": run_id,
        "status": "rejected",
        "candidate": approval_run["candidate"],
    }


@app.get("/runs/pending")
def list_pending_runs() -> dict:
    return {"runs": get_pending_approval_runs()}

@app.post("/inputs/invoice")
async def upload_invoice(file: UploadFile = File(...)) -> dict:
    content = await file.read()

    try:
        normalized_input = store_upload(
            filename=file.filename,
            content_type=file.content_type,
            content=content,
        )
    except UploadValidationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    return normalized_input.model_dump(mode="json")

@app.post("/inputs/invoice/extract")
async def upload_and_extract_invoice(
    file: UploadFile = File(...),
) -> dict:
    content = await file.read()

    try:
        normalized_input = store_upload(
            filename=file.filename or "uploaded-file",
            content_type=file.content_type or "application/octet-stream",
            content=content,
        )
    except UploadValidationError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    try:
        if normalized_input.source_type == "photo":
            candidate = extract_invoice_with_sie(normalized_input)
        else:
            candidate = extract_invoice(normalized_input)
    except (RuntimeError, ValueError) as error:
        raise HTTPException(
            status_code=400,
            detail=f"Invoice extraction failed: {error}",
        ) from error

    return {
        "input": normalized_input.model_dump(mode="json"),
        "candidate": candidate.model_dump(mode="json"),
    }

@app.post("/inputs/invoice/submit")
async def submit_invoice_for_approval(
    file: UploadFile = File(...),
) -> dict:
    content = await file.read()

    try:
        normalized_input = store_upload(
            filename=file.filename or "uploaded-file",
            content_type=file.content_type or "application/octet-stream",
            content=content,
        )
    except UploadValidationError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    try:
        if normalized_input.source_type == "photo":
            candidate = extract_invoice_with_sie(normalized_input)
        elif normalized_input.source_type == "pdf":
            rendered_pages = render_pdf_pages(
                normalized_input.storage_path
            )
            first_page_input = normalized_input.model_copy(
                update={
                    "source_type": "photo",
                    "filename": rendered_pages[0].name,
                    "mime_type": "image/png",
                    "storage_path": str(rendered_pages[0]),
                }
            )
            candidate = extract_invoice_with_sie(first_page_input)
        else:
            candidate = extract_invoice(normalized_input)
    except (RuntimeError, ValueError, OSError) as error:
        raise HTTPException(
            status_code=502,
            detail=f"Invoice extraction failed: {error}",
        ) from error

    totals_result = validate_invoice_totals(candidate)
    confidence_result = validate_extraction_confidence(candidate)
    hsn_result = validate_invoice_hsn(candidate)
    hsn_prediction_result = validate_hsn_predictions(candidate, reranker=rerank_hsn_candidates)
    gstin_result = validate_gstin_format(candidate)
    gstr_2b_result = validate_mock_gstr_2b(candidate)
    blocked_category_result = validate_blocked_categories(candidate)
    party_match = match_party(
        party_name=candidate.supplier_name,
        known_parties=get_party_names(),
    )

    all_rules_pass = (
        totals_result.status == "pass"
        and confidence_result.status == "pass"
        and hsn_result.status == "pass"
        and hsn_prediction_result.status == "pass"
        and gstin_result.status == "pass"
        and gstr_2b_result.status == "pass"
        and blocked_category_result.status == "pass"
        and party_match.status == "matched"
    )

    run_status = (
        "needs_approval"
        if all_rules_pass
        else "held"
    )

    run_id = str(uuid4())

    save_approval_run(
        run_id=run_id,
        candidate=candidate.model_dump(mode="json"),
        status=run_status,
    )

    return {
        "run_id": run_id,
        "status": run_status,
        "rule_result": totals_result.model_dump(mode="json"),
        "rule_results": [
            totals_result.model_dump(mode="json"),
            confidence_result.model_dump(mode="json"),
            hsn_result.model_dump(mode="json"),
            hsn_prediction_result.model_dump(mode="json"),
            gstin_result.model_dump(mode="json"),
            gstr_2b_result.model_dump(mode="json"),
            blocked_category_result.model_dump(mode="json"),
        ],
        "party_match": party_match.model_dump(mode="json"),
        "input": normalized_input.model_dump(mode="json"),
        "candidate": candidate.model_dump(mode="json"),
        "next_action": f"/runs/{run_id}/approve",
    }
