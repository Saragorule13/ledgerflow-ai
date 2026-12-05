from typing import Any, TypedDict

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from infer.database import get_approval_run
from infer.graph.fake_invoice import post_to_ledger


class InvoiceWorkflowState(TypedDict, total=False):
    run_id: str
    input_type: str
    candidate: dict[str, Any]
    payment: dict[str, Any]
    payment_match: dict[str, Any]
    reminder_id: int
    status: str
    approval: dict[str, Any]


def build_candidate(state: InvoiceWorkflowState) -> dict[str, Any]:
    if state.get("input_type") == "payment":
        return {"status": "payment_received"}

    candidate = state.get("candidate")
    if candidate is None:
        legacy_run = get_approval_run(state["run_id"])
        if legacy_run is None:
            raise ValueError("Invoice workflow requires an extracted candidate.")
        candidate = legacy_run["candidate"]

    return {
        "candidate": candidate,
        "status": "needs_approval",
    }


def wait_for_approval(state: InvoiceWorkflowState) -> dict[str, Any]:
    decision = interrupt(
        {
            "run_id": state["run_id"],
            "candidate": state["candidate"],
            "message": "Approve this invoice?",
        }
    )

    approved = decision.get("approved", False)

    return {
        "approval": decision,
        "status": "approved" if approved else "rejected",
    }


def wait_for_payment_approval(state: InvoiceWorkflowState) -> dict[str, Any]:
    payment_match = state["payment_match"]
    if payment_match["status"] != "partial":
        return {"status": payment_match["status"]}

    decision = interrupt(
        {
            "run_id": state["run_id"],
            "reminder_id": state.get("reminder_id"),
            "payment_match": payment_match,
            "message": "Approve this payment reminder?",
        }
    )

    approved = decision.get("approved", False)
    return {
        "approval": decision,
        "status": "reminder_approved" if approved else "reminder_rejected",
    }


def choose_approval_branch(state: InvoiceWorkflowState) -> str:
    if state.get("input_type") == "payment":
        return "payment"
    return "invoice"


def finish_workflow(state: InvoiceWorkflowState) -> dict[str, Any]:
    if state["status"] == "approved":
        post_to_ledger(
            {
                "run_id": state["run_id"],
                "candidate": state["candidate"],
            }
        )
    return {"status": state["status"]}


def create_invoice_workflow(checkpointer: PostgresSaver):
    builder = StateGraph(InvoiceWorkflowState)

    builder.add_node("build_candidate", build_candidate)
    builder.add_node("wait_for_approval", wait_for_approval)
    builder.add_node("wait_for_payment_approval", wait_for_payment_approval)
    builder.add_node("finish", finish_workflow)

    builder.add_edge(START, "build_candidate")
    builder.add_conditional_edges(
        "build_candidate",
        choose_approval_branch,
        {
            "invoice": "wait_for_approval",
            "payment": "wait_for_payment_approval",
        },
    )
    builder.add_edge("wait_for_approval", "finish")
    builder.add_edge("wait_for_payment_approval", "finish")
    builder.add_edge("finish", END)

    return builder.compile(checkpointer=checkpointer)
