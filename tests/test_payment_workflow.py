from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from infer.graph.persistent_invoice import create_invoice_workflow


def test_partial_payment_pauses_and_resumes():
    graph = create_invoice_workflow(InMemorySaver())
    config = {"configurable": {"thread_id": "payment-thread-1"}}

    first = graph.invoke(
        {
            "run_id": "payment-thread-1",
            "input_type": "payment",
            "payment": {"utr": "UPI-1", "amount": "500.00"},
            "payment_match": {
                "status": "partial",
                "invoice_number": "DEMO-001",
                "amount_due": "680.00",
            },
            "reminder_id": 1,
        },
        config,
    )

    assert "__interrupt__" in first

    resumed = graph.invoke(Command(resume={"approved": True}), config)

    assert resumed["status"] == "reminder_approved"
