"""Apply every pending SQL migration in db/migrations, in filename order.

Applied files are recorded in schema_migrations, so running this on every
deploy is safe. Each file runs in its own transaction.
"""

from pathlib import Path

import psycopg

from infer.database import get_connection

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "db" / "migrations"


def main() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                filename TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        connection.commit()

        applied = {
            row[0]
            for row in connection.execute("SELECT filename FROM schema_migrations")
        }
        if not applied and _table_exists(connection, "invoices"):
            raise SystemExit(
                "Database already has tables but no schema_migrations history. "
                "Refusing to re-run migrations; record the applied files first."
            )

        pending = sorted(
            path for path in MIGRATIONS_DIR.glob("*.sql") if path.name not in applied
        )
        for path in pending:
            with connection.transaction():
                connection.execute(path.read_text(encoding="utf-8"))
                connection.execute(
                    "INSERT INTO schema_migrations (filename) VALUES (%s)",
                    (path.name,),
                )
            print(f"Applied migration: {path.name}")

    print(f"Migrations up to date ({len(applied) + len(pending)} applied).")


def _table_exists(connection: psycopg.Connection, name: str) -> bool:
    row = connection.execute("SELECT to_regclass(%s)", (f"public.{name}",)).fetchone()
    return row is not None and row[0] is not None


if __name__ == "__main__":
    main()
