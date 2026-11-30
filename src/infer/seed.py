from infer.database import get_connection


def seed() -> None:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO parties (name, gstin, language)
                VALUES (%s, %s, %s)
                ON CONFLICT (name) DO NOTHING
                """,
                ("Sharma Traders & Co.", "27AABCU9603R1ZM", "hinglish"),
            )
            cursor.execute(
                """
                INSERT INTO parties (name, gstin, language)
                VALUES (%s, %s, %s)
                ON CONFLICT (name) DO NOTHING
                """,
                ("Gupta Wholesale", "27AAACG1234A1ZQ", "hindi"),
            )
        connection.commit()
    print("Seed data inserted.")


if __name__ == "__main__":
    seed()
