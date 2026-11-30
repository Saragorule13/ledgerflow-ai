from uuid import uuid4

from fastapi import FastAPI, HTTPException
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
