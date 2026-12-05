from collections.abc import Iterator
from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver

from infer.config import get_settings


@contextmanager
def postgres_checkpointer() -> Iterator[PostgresSaver]:
    settings = get_settings()

    with PostgresSaver.from_conn_string(settings.database_url) as checkpointer:
        checkpointer.setup()
        yield checkpointer