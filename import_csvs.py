import csv
import json
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(r"C:\Users\admin\Documents\VARUN PRACTICAL FILES")
DB_PATH = PROJECT_DIR / "devices.db"
BACKUP_PATH = PROJECT_DIR / "devices_backup.db"
CSV_DIR = PROJECT_DIR / "new_csvs"

NAME_COLS = ("name", "title", "product_name", "model", "device_name", "item_name")
PRICE_COLS = ("price_inr", "price", "selling_price", "mrp", "amount", "cost")
TYPE_COLS = ("device_type", "category", "type", "sub_category", "product_type")


def norm_key(col: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", col.strip().lower()).strip("_")


def parse_price(raw: Any) -> int:
    if raw is None:
        return 0
    s = str(raw).strip()
    if not s:
        return 0
    # Handle USD/INR rough hints if explicitly marked, otherwise extract numeric INR
    cleaned = re.sub(r"[^\d.]", "", s)
    if not cleaned:
        return 0
    try:
        val = float(cleaned)
        return int(round(val))
    except ValueError:
        return 0


def infer_device_type(row: dict[str, str], filename: str, name: str) -> str:
    for col in TYPE_COLS:
        val = row.get(col, "").strip().lower()
        if val:
            return val
    blob = f"{filename} {name}".lower()
    for tag, keywords in (
        ("laptop", ("laptop", "notebook", "macbook", "zenbook", "tuf", "legion", "ideapad")),
        ("phone", ("phone", "smartphone", "mobile", "iphone", "pixel", "galaxy")),
        ("gpu", ("rtx", "gtx", "radeon", "rx ", "graphics card", "gpu")),
        ("cpu", ("ryzen", "core i", "processor", "cpu")),
        ("ram", ("ddr4", "ddr5", "memory", "ram")),
        ("console", ("playstation", "ps5", "xbox", "nintendo", "switch")),
        ("audio", ("earphone", "earbud", "headphone", "headset", "anc")),
    ):
        if any(k in blob for k in keywords):
            return tag
    return "electronics"


def pick_first(row: dict[str, str], candidates: tuple[str, ...]) -> str:
    for c in candidates:
        val = row.get(c, "").strip()
        if val:
            return val
    return ""


def read_csv_rows(csv_path: Path) -> list[dict[str, str]]:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            with csv_path.open("r", encoding=encoding, newline="") as f:
                reader = csv.DictReader(f)
                if not reader.fieldnames:
                    return []
                out: list[dict[str, str]] = []
                for raw_row in reader:
                    normed = {
                        norm_key(k): (v.strip() if isinstance(v, str) else "")
                        for k, v in raw_row.items()
                        if k is not None
                    }
                    if any(normed.values()):
                        out.append(normed)
                return out
        except UnicodeDecodeError:
            continue
    raise RuntimeError(f"Could not decode CSV: {csv_path}")


def main() -> None:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found: {DB_PATH}")
    if not CSV_DIR.exists():
        raise FileNotFoundError(f"Folder not found: {CSV_DIR}")

    csv_files = sorted(CSV_DIR.glob("*.csv"))
    if not csv_files:
        print(f"No .csv files found in {CSV_DIR}")
        return

    # 1. Backup before mutating
    shutil.copy2(DB_PATH, BACKUP_PATH)
    print(f"Backed up devices.db -> {BACKUP_PATH.name}")

    conn = sqlite3.connect(DB_PATH, timeout=60)
    try:
        cols_info = conn.execute("PRAGMA table_info(devices)").fetchall()
        table_cols = {r[1] for r in cols_info}
        required = {"name", "device_type", "price_inr"}
        if not required.issubset(table_cols):
            raise RuntimeError(f"Unexpected devices schema: {sorted(table_cols)}")
        has_specs = "specs_json" in table_cols

        existing = {
            (r[0].strip().lower(), int(r[1] or 0))
            for r in conn.execute("SELECT name, price_inr FROM devices").fetchall()
            if r[0]
        }

        inserted = 0
        skipped_dupe = 0
        skipped_empty = 0

        for csv_path in csv_files:
            rows = read_csv_rows(csv_path)
            file_inserted = 0
            for row in rows:
                name = pick_first(row, NAME_COLS)
                if not name:
                    skipped_empty += 1
                    continue
                price_inr = parse_price(pick_first(row, PRICE_COLS))
                device_type = infer_device_type(row, csv_path.stem, name)

                dedup_key = (name.lower(), price_inr)
                if dedup_key in existing:
                    skipped_dupe += 1
                    continue

                specs = {k: v for k, v in row.items() if v}
                specs["_source_file"] = csv_path.name

                if has_specs:
                    conn.execute(
                        "INSERT INTO devices (name, device_type, price_inr, specs_json) VALUES (?, ?, ?, ?)",
                        (name, device_type, price_inr, json.dumps(specs, ensure_ascii=False)),
                    )
                else:
                    conn.execute(
                        "INSERT INTO devices (name, device_type, price_inr) VALUES (?, ?, ?)",
                        (name, device_type, price_inr),
                    )
                existing.add(dedup_key)
                inserted += 1
                file_inserted += 1

            print(f"  {csv_path.name}: +{file_inserted} rows")

        # 2. Rebuild FTS5 index cleanly
        fts_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='devices_fts'"
        ).fetchone()
        if fts_exists:
            conn.execute("INSERT INTO devices_fts(devices_fts) VALUES('rebuild')")
            print("Rebuilt devices_fts index.")
        else:
            print("Warning: devices_fts table not found; skipped FTS rebuild.")

        conn.commit()
        total_devices = conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0]
        print(
            f"Done. Inserted={inserted}, DuplicatesSkipped={skipped_dupe}, "
            f"EmptySkipped={skipped_empty}, TotalDevices={total_devices}"
        )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
