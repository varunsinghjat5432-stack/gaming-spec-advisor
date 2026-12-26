import re
from typing import Any

FEATURE_PHONE_RE = re.compile(
    r"\b(keypad|feature\s*phone|basic\s*phone|flip\s*phone|clam\s*shell)\b",
    re.IGNORECASE,
)

def _normalize_name(name: str) -> str:
    cleaned = re.sub(r"\|.*$", "", name or "").lower()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned

def filter_and_dedupe_candidates(
    query: str,
    candidates: list[dict[str, Any]],
    limit: int = 5,
) -> list[dict[str, Any]]:
    q = (query or "").lower()
    wants_feature_phone = bool(FEATURE_PHONE_RE.search(q))
    is_phone_query = bool(re.search(r"\b(phone|smartphone|mobile|5g|android|iphone)\b", q))

    filtered: list[dict[str, Any]] = []
    for item in candidates:
        name = str(item.get("name", ""))
        device_type = str(item.get("device_type", "")).lower()
        if is_phone_query and not wants_feature_phone:
            if FEATURE_PHONE_RE.search(name) or "feature" in device_type:
                continue
        filtered.append(item)

    pool = filtered if filtered else candidates

    deduped: dict[tuple[str, str], dict[str, Any]] = {}
    for item in pool:
        dtype = str(item.get("device_type", "device")).strip().lower()
        norm_key = (dtype, _normalize_name(str(item.get("name", ""))))
        price = item.get("price_inr")

        existing = deduped.get(norm_key)
        if existing is None:
            deduped[norm_key] = item
            continue

        old_price = existing.get("price_inr")
        if old_price is None and price is not None:
            deduped[norm_key] = item
        elif price is not None and old_price is not None and price < old_price:
            deduped[norm_key] = item

    return list(deduped.values())[:limit]
