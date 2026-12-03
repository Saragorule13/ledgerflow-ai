from contextlib import asynccontextmanager

from fastapi import FastAPI
from langgraph.checkpoint.postgres import PostgresSaver

from infer.config import get_settings
from infer.graph.persistent_invoice import create_invoice_workflow


@asynccontextmanager
async def graph_lifespan(app: FastAPI):
    settings = get_settings()
    with PostgresSaver.from_conn_string(settings.database_url) as checkpointer:
        checkpointer.setup()
        app.state.invoice_graph = create_invoice_workflow(checkpointer)
        yield
