import json
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4
from infer.adapters.pdf_renderer import render_pdf_pages
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from langgraph.types import Command
from fastapi.responses import PlainTextResponse
from infer.config import get_settings
from infer.database import (
    check_database,
    get_approval_run,
    get_pending_approval_runs,
    mark_approval_run_posted,
    mark_approval_run_rejected,
    save_approval_run,
    get_open_invoices,
    save_payment_match,
    save_reminder_draft,
    get_reminder_draft,
    mark_reminder_decided,
    get_existing_invoice_keys,
    get_pending_reminder_drafts,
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
from infer.adapters.payment_csv import PaymentCsvValidationError, parse_payment_csv
from infer.rules.payment_matching import OpenInvoice, match_payments
from infer.rules.payment_reminders import build_payment_reminder
from infer.rules.duplicate_rules import ExistingInvoice, validate_duplicate_invoice
from infer.adapters.whatsapp import parse_meta_message, verify_meta_signature
from infer.adapters.whatsapp_routing import route_inbound_message
from infer.schemas.inbound import InboundMessage
from infer.schemas.invoice import NormalizedInput
from infer.adapters.whatsapp_outbound import parse_approval_reply
from infer.adapters.voice_notes import normalize_voice_note
from infer.adapters.sie_transcriber import transcribe_voice_note
from infer.rules.reply_rules import detect_reply_language
from infer.graph.runtime import graph_lifespan

settings = get_settings()
SEEN_WHATSAPP_MESSAGE_IDS: set[str] = set()
WHATSAPP_INBOUND_QUEUE: list[dict] = []

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=graph_lifespan,
)


@app.get("/webhook/whatsapp", response_class=PlainTextResponse)
def verify_whatsapp_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> str:
    if (
        hub_mode != "subscribe"
        or hub_verify_token != settings.whatsapp_verify_token
        or hub_challenge is None
    ):
        raise HTTPException(status_code=403, detail="Webhook verification failed")
    return hub_challenge


@app.post("/webhook/whatsapp")
async def receive_whatsapp_webhook(request: Request) -> dict:
    raw_body = await request.body()
    if not verify_meta_signature(
        raw_body,
        request.headers.get("x-hub-signature-256"),
        settings.whatsapp_app_secret,
    ):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    try:
        message = parse_meta_message(await request.json())
    except (ValueError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if message.message_id in SEEN_WHATSAPP_MESSAGE_IDS:
        return {
            "status": "duplicate",
            "message_id": message.message_id,
        }

    SEEN_WHATSAPP_MESSAGE_IDS.add(message.message_id)
    WHATSAPP_INBOUND_QUEUE.append(message.model_dump(mode="json"))
    return {
        "status": "accepted",
        "message": message.model_dump(mode="json"),
        "route": route_inbound_message(message),
    }


@app.get("/dev/whatsapp/inbox")
def list_dev_whatsapp_inbox() -> dict:
    return {"messages": WHATSAPP_INBOUND_QUEUE}


@app.post("/dev/whatsapp/process")
async def process_dev_whatsapp_message(payload: dict) -> dict:
    message_id = payload.get("message_id")
    queued = next(
        (item for item in WHATSAPP_INBOUND_QUEUE if item["message_id"] == message_id),
        None,
    )
    if queued is None:
        raise HTTPException(status_code=404, detail="Message is not in the dev inbox")

    media_path = payload.get("storage_path")
    if not media_path:
        raise HTTPException(status_code=400, detail="storage_path is required")

    path = Path(media_path)
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"Media file not found: {path}")

    route = route_inbound_message(InboundMessage(**queued))
    if route not in {"invoice", "voice"}:
        return {
            "status": "held",
            "message_id": message_id,
            "route": route,
            "reason": "This message type has no processing pipeline yet.",
        }

    class LocalUpload:
        filename = payload.get("filename") or path.name
        content_type = payload.get("mime_type") or "application/octet-stream"

        async def read(self):
            return path.read_bytes()

    if route == "voice":
        normalized_audio = normalize_voice_note(path, Path("data/media/voice"))
        transcript = transcribe_voice_note(normalized_audio)
        return {
            "status": "processed",
            "message_id": message_id,
            "route": route,
            "transcript": transcript,
            "language": detect_reply_language(transcript),
        }

    if path.suffix.lower() == ".csv":
        result = await submit_payments_for_matching(LocalUpload())
    else:
        result = await submit_invoice_for_approval(LocalUpload())

    return {
        "status": "processed",
        "message_id": message_id,
        "route": route,
        "result": result,
    }


@app.post("/dev/whatsapp/approval-reply")
def process_dev_whatsapp_approval_reply(payload: dict) -> dict:
    try:
        approval_id, decision = parse_approval_reply(payload)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if approval_id.startswith("reminder-"):
        try:
            reminder_id = int(approval_id.removeprefix("reminder-"))
        except ValueError as error:
            raise HTTPException(status_code=400, detail="Invalid reminder approval ID") from error

        result = (
            approve_reminder(reminder_id)
            if decision == "approve"
            else reject_reminder(reminder_id)
        )
        return {"decision": decision, "result": result}

    if approval_id.startswith("invoice-"):
        run_id = approval_id.removeprefix("invoice-")
        result = (
            approve_fake_invoice(run_id)
            if decision == "approve"
            else reject_fake_invoice(run_id)
        )
        return {"decision": decision, "result": result}

    raise HTTPException(status_code=400, detail="Unsupported approval ID")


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
    fake_input = NormalizedInput(
        source_type="pdf",
        filename="fake_invoice_demo.pdf",
        mime_type="application/pdf",
        storage_path="data/media/fake_invoice_demo.pdf",
        received_at=datetime.now(timezone.utc),
    )
    candidate = extract_invoice(fake_input).model_dump(mode="json")
    config = {"configurable": {"thread_id": run_id}}
    result = app.state.invoice_graph.invoke(
        {"run_id": run_id, "candidate": candidate},
        config,
    )
    save_approval_run(run_id, result["candidate"])

    return {
        "run_id": run_id,
        "status": "needs_approval",
        "candidate": result["candidate"],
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

    result = app.state.invoice_graph.invoke(
        Command(resume={"approved": True}),
        {"configurable": {"thread_id": run_id}},
    )
    mark_approval_run_posted(run_id)

    return {
        "run_id": run_id,
        "status": result.get("status", "posted"),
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
        result = app.state.invoice_graph.invoke(
            Command(resume={"approved": False}),
            {"configurable": {"thread_id": run_id}},
        )
        mark_approval_run_rejected(run_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    return {
        "run_id": run_id,
        "status": result.get("status", "rejected"),
        "candidate": approval_run["candidate"],
    }


@app.get("/runs/pending")
def list_pending_runs() -> dict:
    return {"runs": get_pending_approval_runs()}


@app.get("/approvals/pending")
def list_pending_approvals() -> dict:
    invoice_approvals = [
        {
            "kind": "invoice",
            **approval,
            "next_action": f"/runs/{approval['run_id']}/approve",
        }
        for approval in get_pending_approval_runs()
    ]
    reminder_approvals = [
        {"kind": "payment_reminder", **reminder}
        for reminder in get_pending_reminder_drafts()
    ]

    return {
        "approvals": invoice_approvals + reminder_approvals,
    }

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
    duplicate_result = validate_duplicate_invoice(
        candidate,
        [ExistingInvoice(**invoice) for invoice in get_existing_invoice_keys()],
    )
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
        and duplicate_result.status == "pass"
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

    if run_status == "needs_approval":
        app.state.invoice_graph.invoke(
            {
                "run_id": run_id,
                "candidate": candidate.model_dump(mode="json"),
            },
            {"configurable": {"thread_id": run_id}},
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
            duplicate_result.model_dump(mode="json"),
        ],
        "party_match": party_match.model_dump(mode="json"),
        "input": normalized_input.model_dump(mode="json"),
        "candidate": candidate.model_dump(mode="json"),
        "next_action": f"/runs/{run_id}/approve",
    }


@app.post("/inputs/payments/submit")
async def submit_payments_for_matching(file: UploadFile = File(...)) -> dict:
    content = await file.read()

    try:
        payments = parse_payment_csv(content)
    except PaymentCsvValidationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    open_invoices = [
        OpenInvoice(**invoice)
        for invoice in get_open_invoices()
    ]
    matches = match_payments(payments, open_invoices)
    results = []

    for payment, match in zip(payments, matches):
        payment_id = save_payment_match(payment, match)
        reminder = build_payment_reminder(payment.payer_name, match)
        reminder_id = None
        if reminder and match.invoice_number:
            reminder_id = save_reminder_draft(
                payment_id=payment_id,
                invoice_number=match.invoice_number,
                message=reminder,
            )

        if reminder_id is not None:
            app.state.invoice_graph.invoke(
                {
                    "run_id": f"reminder-{reminder_id}",
                    "input_type": "payment",
                    "payment": payment.model_dump(mode="json"),
                    "payment_match": match.model_dump(mode="json"),
                    "reminder_id": reminder_id,
                },
                {"configurable": {"thread_id": f"reminder-{reminder_id}"}},
            )

        results.append(
            {
                "payment_id": payment_id,
                "payment": payment.model_dump(mode="json"),
                "match": match.model_dump(mode="json"),
                "reminder_id": reminder_id,
                "next_action": (
                    f"/reminders/{reminder_id}/approve"
                    if reminder_id
                    else None
                ),
            }
        )

    return {"payments": results}


@app.post("/reminders/{reminder_id}/approve")
def approve_reminder(reminder_id: int) -> dict:
    reminder = get_reminder_draft(reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Unknown reminder")
    if reminder["status"] != "needs_approval":
        raise HTTPException(
            status_code=409,
            detail=f"Reminder is already {reminder['status']}",
        )

    try:
        app.state.invoice_graph.invoke(
            Command(resume={"approved": True}),
            {"configurable": {"thread_id": f"reminder-{reminder_id}"}},
        )
        mark_reminder_decided(reminder_id, "approved")
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    return {**reminder, "status": "approved"}


@app.post("/reminders/{reminder_id}/reject")
def reject_reminder(reminder_id: int) -> dict:
    reminder = get_reminder_draft(reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="Unknown reminder")
    if reminder["status"] != "needs_approval":
        raise HTTPException(
            status_code=409,
            detail=f"Reminder is already {reminder['status']}",
        )

    try:
        app.state.invoice_graph.invoke(
            Command(resume={"approved": False}),
            {"configurable": {"thread_id": f"reminder-{reminder_id}"}},
        )
        mark_reminder_decided(reminder_id, "rejected")
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    return {**reminder, "status": "rejected"}
