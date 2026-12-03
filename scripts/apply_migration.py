from pathlib import Path

import psycopg

from infer.config import get_settings


def main() -> None:
    migration_path = (
        Path(__file__).resolve().parents[1]
        / "db"
        / "migrations"
        / "003_payments_and_reminders.sql"
    )
    sql = migration_path.read_text(encoding="utf-8")

    with psycopg.connect(get_settings().database_url) as connection:
        connection.execute(sql)
        connection.commit()

    print(f"Applied migration: {migration_path.name}")


if __name__ == "__main__":
    main()
