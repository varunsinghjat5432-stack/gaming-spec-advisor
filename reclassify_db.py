import sqlite3
from pathlib import Path

DB_PATH = Path(r"C:\Users\admin\Documents\VARUN PRACTICAL FILES\devices.db")

RULES = [
    ("gpu", ["%rtx%", "%gtx%", "%radeon rx%", "%graphics card%", "%video card%", "%graphics processor%"]),
    ("laptop", ["%laptop%", "%notebook%", "%macbook%", "%chromebook%", "%ultrabook%"]),
    ("desktop", ["%desktop%", "%all-in-one%", "%tower pc%", "%mini pc%"]),
    ("phone", ["%smartphone%", "%iphone%", "%galaxy s%", "%redmi%", "%oneplus%", "%pixel%"]),
    ("earphones", ["%earphone%", "%earbud%", "%headset%", "%headphone%", "%tws%", "%neckband%"]),
]


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found: {DB_PATH}")

    conn = sqlite3.connect(DB_PATH, timeout=30)
    try:
        cur = conn.cursor()

        print("Before reclassification:")
        for dev_type, cnt in cur.execute(
            "SELECT device_type, COUNT(*) FROM devices GROUP BY device_type ORDER BY COUNT(*) DESC"
        ):
            print(f"  {dev_type}: {cnt:,}")

        for dev_type, patterns in RULES:
            for pat in patterns:
                cur.execute(
                    """
                    UPDATE devices
                    SET device_type = ?
                    WHERE device_type = 'electronics'
                      AND (LOWER(name) LIKE ? OR LOWER(COALESCE(specs_json, '')) LIKE ?)
                    """,
                    (dev_type, pat, pat),
                )

        cur.execute("DROP TABLE IF EXISTS devices_fts")
        cur.execute(
            """
            CREATE VIRTUAL TABLE devices_fts USING fts5(
                name, device_type, specs_json,
                content='devices', content_rowid='id'
            )
            """
        )
        cur.execute("INSERT INTO devices_fts(devices_fts) VALUES('rebuild')")
        conn.commit()

        print("\nAfter reclassification:")
        for dev_type, cnt in cur.execute(
            "SELECT device_type, COUNT(*) FROM devices GROUP BY device_type ORDER BY COUNT(*) DESC"
        ):
            print(f"  {dev_type}: {cnt:,}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()