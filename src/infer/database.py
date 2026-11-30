from collections.abc import Generator

import psycopg

from infer.config import get_settings


def get_connection() -> psycopg.Connection:
    return psycopg.connect(get_settings().database_url)


def check_database() -> bool:
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                return cursor.fetchone() == (1,)
    except psycopg.Error:
        return False


def connection() -> Generator[psycopg.Connection, None, None]:
    with get_connection() as database_connection:
        yield database_connection
