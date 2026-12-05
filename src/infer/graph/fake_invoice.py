from typing import Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from psycopg.errors import UniqueViolation
from psycopg.types.json import Json

from infer.database import get_connection


class InvoiceState(TypedDict, total=False):
    run_id: str
    candidate: dict[str, Any]
    status: str


def build_candidate(state: InvoiceState) -> dict[str, Any]:
    return {
        "candidate": {
            "supplier": "Sharma Traders & Co.",
            "gstin": "27AABCU9603R1ZM",
            "invoice_number": "DEMO-001",
            "total_amount": "1180.00",
            "currency": "INR",
            "confidence": 0.98,
            "source": "fake_fixture",
        },
        "status": "needs_approval",
    }


def approval_gate(state: InvoiceState) -> dict[str, Any]:
    interrupt(
        {
            "message": "Approve this invoice candidate?",
            "candidate": state["candidate"],
        }
    )
    return {"status": "approved"}


def post_to_ledger(state: InvoiceState) -> dict[str, Any]:
    candidate = state["candidate"]

    with get_connection() as connection:
        with connection.cursor() as cursor:
            try:
                cursor.execute(
                    """
                    INSERT INTO invoices
                        (external_ref, invoice_number, total_amount, status, raw_json)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (external_ref) DO NOTHING
                    RETURNING id
                    """,
                    (
                        state["run_id"],
                        candidate["invoice_number"],
                        candidate["total_amount"],
                        "posted",
                        Json(candidate),
                    ),
                )
            except UniqueViolation as error:
                raise RuntimeError(
                    f"Invoice {candidate['invoice_number']} from "
                    f"{candidate.get('supplier_name', 'unknown supplier')} already exists."
                ) from error

            invoice_row = cursor.fetchone()
            if invoice_row is None:
                raise RuntimeError(
                    f"Invoice run {state['run_id']} has already been posted."
                )

            cursor.execute(
                """
                INSERT INTO audit_events (run_id, event_type, payload)
                VALUES (%s, %s, %s)
                """,
                (
                    state["run_id"],
                    "invoice_posted",
                    Json(
                        {
                            "invoice_id": invoice_row[0]
                            if invoice_row
                            else None
                        }
                    ),
                ),
            )

            # Keep the approval and ledger state in the same transaction.
            # If either insert or this update fails, the whole transaction rolls back.
            cursor.execute(
                """
                UPDATE approval_runs
                SET status = 'posted', approved_at = now()
                WHERE run_id = %s AND status = 'needs_approval'
                """,
                (state["run_id"],),
            )

        connection.commit()

    return {"status": "posted"}


builder = StateGraph(InvoiceState)

builder.add_node("build_candidate", build_candidate)
builder.add_node("approval_gate", approval_gate)
builder.add_node("post_to_ledger", post_to_ledger)

builder.add_edge(START, "build_candidate")
builder.add_edge("build_candidate", "approval_gate")
builder.add_edge("approval_gate", "post_to_ledger")
builder.add_edge("post_to_ledger", END)

graph = builder.compile(checkpointer=MemorySaver())
