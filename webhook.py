import os, re, sqlite3
from pathlib import Path
from typing import Any
from webhook_filters import filter_and_dedupe_candidates
from fastapi import FastAPI, HTTPException
from google import genai
from google.genai import types
from pydantic import BaseModel

DB_PATH = Path(os.getenv("DEVICES_DB_PATH", r"C:\Users\admin\Documents\VARUN PRACTICAL FILES\devices.db"))
MODEL_ID = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
app = FastAPI(title="Hardware RAG Webhook")

STOPWORDS = {"under", "below", "above", "over", "best", "good", "top", "for", "with", "and", "the", "a", "an", "in", "of", "to", "me", "find", "show", "give", "want", "need", "suggest", "recommend", "price", "budget", "inr", "rs", "rupees"}

class RecommendRequest(BaseModel):
    query: str
    max_price_inr: int | None = None
    limit: int = 5

def extract_budget(query: str) -> int | None:
    m = re.search(r"(?:under|below|less than|max|budget)\s*(?:rs\.?|inr|₹)?\s*(\d{3,7})", query.lower())
    return int(m.group(1)) if m else None


ACCESSORY_WORDS = ("lens", "socket", "holder", "case", "cover", "charger", "cable", "stand", "mount", "tempered", "glass", "pouch", "tripod", "gimbal", "selfie", "ring", "fan", "usb", "otg", "expander", "amplifier", "adapter", "splitter", "dock")

def _is_phone_query(q: str) -> bool:
    ql = q.lower()
    if any(k in ql for k in ("keypad", "feature phone", "button phone")):
        return False
    return any(k in ql for k in ("phone", "smartphone", "android", "iphone", "5g", "4g", "mobile"))

def search_devices(query: str, max_price_inr: int | None = None, limit: int = 5) -> list[dict[str, Any]]:
    tokens = [t for t in re.findall(r"[A-Za-z0-9]+", query.lower()) if not t.isdigit() and t not in STOPWORDS and len(t) > 1][:6]
    if not tokens:
        tokens = ["laptop"]
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        for op in (" AND ", " OR "):
            fts = op.join(f'"{t}"' for t in tokens)
            sql = "SELECT d.id, d.name, d.device_type, d.price_inr, d.specs_json FROM devices_fts f JOIN devices d ON d.id = f.rowid WHERE devices_fts MATCH ?"
            params: list[Any] = [fts]
            if max_price_inr is not None:
                sql += " AND d.price_inr > 0 AND d.price_inr <= ?"
                params.append(max_price_inr)
            sql += " ORDER BY bm25(devices_fts) LIMIT ?"
            params.append(limit)
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
            if rows:
                if _is_phone_query(query):
                    cleaned = [
                        r for r in rows
                        if not any(w in (r.get("name") or "").lower() for w in ACCESSORY_WORDS)
                    ]
                    if cleaned:
                        return cleaned
                return rows
        return []
    finally:
        conn.close()

def generate_reply(user_query: str, candidates: list[dict[str, Any]]) -> str:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("Missing GEMINI_API_KEY")
    ctx = "\n".join(f"- [{c['device_type']}] {c['name']} | INR {c['price_inr']}" for c in candidates) or "No matches."
    client = genai.Client(api_key=api_key)
    try:
        res = client.models.generate_content(
            model=MODEL_ID,
            contents=f"Query: {user_query}\nCandidates:\n{ctx}",
            config=types.GenerateContentConfig(system_instruction="Recommend only from candidates.", temperature=0.3),
        )
        return (res.text or "No response.").strip()
    finally:
        client.close()

@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "db_exists": DB_PATH.exists(), "model": MODEL_ID}

@app.post("/recommend")
def recommend(req: RecommendRequest) -> dict[str, Any]:
    try:
        budget = req.max_price_inr if req.max_price_inr is not None else extract_budget(req.query)
        raw_cands = search_devices(req.query, budget, max(req.limit * 20, 120))
        cands = filter_and_dedupe_candidates(req.query, raw_cands, limit=req.limit)
        return {"reply": generate_reply(req.query, cands), "candidates": cands}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

@app.post("/webhook")
def webhook(payload: dict[str, Any]) -> dict[str, Any]:
    q = payload.get("queryResult", {}).get("queryText") or payload.get("text") or ""
    budget = extract_budget(q)
    raw_cands = search_devices(q, budget, 120) if q.strip() else []
    cands = filter_and_dedupe_candidates(q, raw_cands, limit=5) if q.strip() else []
    msg = generate_reply(q, cands) if q.strip() else "Ask for hardware and budget."
    return {"fulfillmentText": msg, "fulfillmentMessages": [{"text": {"text": [msg]}}]}
