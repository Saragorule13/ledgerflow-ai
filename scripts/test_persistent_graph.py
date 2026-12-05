from langgraph.types import Command

from infer.graph.checkpointer import postgres_checkpointer
from infer.graph.persistent_invoice import create_invoice_workflow


def main():
    run_id = "persistent-demo-run-001"
    config = {
        "configurable": {
            "thread_id": run_id,
        }
    }

    with postgres_checkpointer() as checkpointer:
        graph = create_invoice_workflow(checkpointer)

        first_result = graph.invoke(
            {
                "run_id": run_id,
            },
            config,
        )

        print("First result:")
        print(first_result)

        resumed_result = graph.invoke(
            Command(resume={"approved": True}),
            config,
        )

        print("Resumed result:")
        print(resumed_result)


if __name__ == "__main__":
    main()