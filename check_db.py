import sqlite3
from pathlib import Path

DB_PATH = Path(r"C:\Users\admin\Documents\VARUN PRACTICAL FILES\devices.db")


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found: {DB_PATH}")

    conn = sqlite3.connect(DB_PATH, timeout=30)
    try:
        cur = conn.cursor()

        print("By device_type:")
        for row in cur.execute(
            "SELECT device_type, COUNT(*) AS n FROM devices GROUP BY device_type ORDER BY n DESC"
        ):
            print(" ", row)

        priced = cur.execute(
            "SELECT COUNT(*) FROM devices WHERE price_inr IS NOT NULL AND price_inr > 0"
        ).fetchone()[0]
        print("\nNon-null prices:", priced)

        print("\nSample rows:")
        for row in cur.execute(
            "SELECT name, device_type, price_inr FROM devices WHERE name != '' LIMIT 5"
        ):
            print(" ", row)

        print("\nSearch check (laptop):")
        for row in cur.execute(
            """
            SELECT d.name, d.device_type, d.price_inr
            FROM devices_fts f
            JOIN devices d ON d.id = f.rowid
            WHERE devices_fts MATCH 'laptop'
            LIMIT 3
            """
        ):
            print(" ", row)
    finally:
        conn.close()


if __name__ == "__main__":
    main()