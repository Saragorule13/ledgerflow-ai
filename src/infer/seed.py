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
            # Demo vendors for scripts/create_fresh_demo_pack.py. Patil is in the
            # mock GSTR-2B list; Joshi is not, so its invoices are held.
            cursor.execute(
                """
                INSERT INTO parties (name, gstin, language)
                VALUES (%s, %s, %s)
                ON CONFLICT (name) DO NOTHING
                """,
                ("Patil Paper Mart", "27AAJFP4821K1Z9", "hinglish"),
            )
            cursor.execute(
                """
                INSERT INTO parties (name, gstin, language)
                VALUES (%s, %s, %s)
                ON CONFLICT (name) DO NOTHING
                """,
                ("Joshi Packaging", "27AAEFJ2058P1Z6", "english"),
            )
            cursor.execute(
                """
                INSERT INTO parties (name, gstin, language)
                VALUES (%s, %s, %s)
                ON CONFLICT (name) DO UPDATE
                SET gstin = EXCLUDED.gstin,
                    language = EXCLUDED.language
                """,
                ("NovaCraft Electricals Pvt. Ltd.", "27AAXCN6482B1Z7", "english"),
            )
            cursor.execute(
                """
                INSERT INTO parties (name, gstin, language)
                VALUES (%s, %s, %s)
                ON CONFLICT (name) DO UPDATE
                SET gstin = EXCLUDED.gstin,
                    language = EXCLUDED.language
                """,
                ("Vertex Cable Systems Pvt. Ltd.", "27AAVCV7821L1Z8", "english"),
            )
        connection.commit()
    print("Seed data inserted.")


if __name__ == "__main__":
    seed()
