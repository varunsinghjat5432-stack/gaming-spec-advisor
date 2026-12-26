import io
import json
import re
import sqlite3
import zipfile
from pathlib import Path

import pandas as pd

BASE_DIR = Path(r"C:\Users\admin\Documents\VARUN PRACTICAL FILES")
ZIP_DIR = Path(r"C:\Users\admin\Downloads\zip files")

ZIP_FILES = [
    ZIP_DIR / "flipkart_com-ecommerce_sample.csv.zip",
    ZIP_DIR / "complete laptop data0.csv.zip",
]

OUT_CSV = BASE_DIR / "combined_devices.csv"
OUT_DB = BASE_DIR / "devices.db"


def parse_price_inr(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    digits = re.sub(r"[^\d.]", "", str(val))
    if not digits:
        return None
    try:
        num = float(digits)
        return int(round(num)) if num > 0 else None
    except ValueError:
        return None


def infer_device_type(name: str, category_text: str = "") -> str:
    text = f"{name} {category_text}".lower()
    if any(k in text for k in ["rtx", "gtx", "radeon rx", "graphics card", "video card", "gpu"]):
        return "gpu"
    if any(k in text for k in ["laptop", "notebook", "macbook", "chromebook", "ultrabook"]):
        return "laptop"
    if any(k in text for k in ["desktop", "all-in-one pc", "tower pc", "mini pc"]):
        return "desktop"
    if any(k in text for k in ["smartphone", "iphone", "mobile phone", "android phone"]):
        return "phone"
    return "electronics"


def read_csv_bytes(raw_bytes: bytes) -> pd.DataFrame:
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(raw_bytes), encoding=enc, low_memory=False)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(
        io.BytesIO(raw_bytes),
        encoding="utf-8",
        encoding_errors="replace",
        low_memory=False,
    )


def iter_csv_frames_from_zip(zip_path: Path, seen_inner_names: set):
    if not zip_path.exists():
        print(f"Missing zip (skipping): {zip_path}")
        return

    print(f"Reading {zip_path.name}...")
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            inner_name = Path(info.filename).name
            lower_name = inner_name.lower()

            if lower_name.endswith(".zip"):
                if inner_name in seen_inner_names:
                    print(f"Skipping duplicate nested zip: {inner_name}")
                    continue
                seen_inner_names.add(inner_name)
                nested_bytes = zf.read(info.filename)
                with zipfile.ZipFile(io.BytesIO(nested_bytes), "r") as nzf:
                    for ninfo in nzf.infolist():
                        if not ninfo.is_dir() and ninfo.filename.lower().endswith(".csv"):
                            n_csv_name = Path(ninfo.filename).name
                            if n_csv_name in seen_inner_names:
                                print(f"Skipping duplicate inner CSV: {n_csv_name}")
                                continue
                            seen_inner_names.add(n_csv_name)
                            df = read_csv_bytes(nzf.read(ninfo.filename))
                            df["_source_file"] = f"{zip_path.name}::{inner_name}::{n_csv_name}"
                            yield df

            elif lower_name.endswith(".csv"):
                if inner_name in seen_inner_names:
                    print(f"Skipping duplicate inner CSV: {inner_name}")
                    continue
                seen_inner_names.add(inner_name)
                df = read_csv_bytes(zf.read(info.filename))
                df["_source_file"] = f"{zip_path.name}::{inner_name}"
                yield df


def normalize_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    cols = {c.lower().strip(): c for c in df.columns}

    name_col = cols.get("product_name") or cols.get("name") or cols.get("title")
    price_col = (
        cols.get("discounted_price")
        or cols.get("retail_price")
        or cols.get("price")
    )
    cat_col = cols.get("product_category_tree") or cols.get("category")

    if not name_col:
        return pd.DataFrame(columns=["name", "device_type", "price_inr", "specs_json", "source"])

    names = df[name_col].fillna("").astype(str).str.strip()
    cats = df[cat_col].fillna("").astype(str) if cat_col else pd.Series([""] * len(df))
    prices = df[price_col].map(parse_price_inr) if price_col else pd.Series([None] * len(df))

    specs = []
    for _, row in df.iterrows():
        payload = {
            str(k): (None if pd.isna(v) else str(v)[:300])
            for k, v in row.items()
            if k != "_source_file"
        }
        specs.append(json.dumps(payload, ensure_ascii=False))

    out = pd.DataFrame({
        "name": names,
        "device_type": [infer_device_type(n, c) for n, c in zip(names, cats)],
        "price_inr": prices,
        "specs_json": specs,
        "source": df["_source_file"].astype(str),
    })
    out = out[out["name"] != ""].copy()
    return out


def main():
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    seen_inner_names = set()
    frames = []

    for zp in ZIP_FILES:
        for raw_df in iter_csv_frames_from_zip(zp, seen_inner_names):
            frames.append(normalize_dataframe(raw_df))

    if not frames:
        raise RuntimeError("No CSV records were loaded from the zip files.")

    combined = pd.concat(frames, ignore_index=True)
    combined = combined.drop_duplicates(subset=["name", "price_inr"], keep="first").reset_index(drop=True)
    combined.to_csv(OUT_CSV, index=False)
    print(f"Wrote {len(combined):,} unique rows to {OUT_CSV}")

    if OUT_DB.exists():
        OUT_DB.unlink()

    conn = sqlite3.connect(OUT_DB)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            device_type TEXT NOT NULL,
            price_inr INTEGER,
            specs_json TEXT,
            source TEXT
        )
    """)

    cur.execute("""
        CREATE VIRTUAL TABLE devices_fts USING fts5(
            name,
            device_type,
            specs_json,
            content='devices',
            content_rowid='id'
        )
    """)

    rows = list(combined[["name", "device_type", "price_inr", "specs_json", "source"]].itertuples(index=False, name=None))
    cur.executemany(
        "INSERT INTO devices (name, device_type, price_inr, specs_json, source) VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    cur.execute("INSERT INTO devices_fts(devices_fts) VALUES('rebuild')")

    conn.commit()
    conn.close()
    print(f"Indexed {len(rows):,} rows into {OUT_DB}")


if __name__ == "__main__":
    main()