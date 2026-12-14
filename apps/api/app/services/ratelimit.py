"""Fixed-window rate limiting stored in MongoDB (works across several API instances)."""
from __future__ import annotations

from datetime import timedelta

from pymongo import ReturnDocument

from ..models import RateLimit, utcnow


async def hit(bucket: str, key: str, limit: int, window_s: int) -> bool:
    """Count one hit; return False when the limit for the current window is exceeded."""
    now = utcnow()
    window = int(now.timestamp()) // window_s
    doc = await RateLimit.get_pymongo_collection().find_one_and_update(
        {"_id": f"{bucket}:{key}:{window}"},
        {"$inc": {"hits": 1}, "$setOnInsert": {"expiresAt": now + timedelta(seconds=window_s)}},
        upsert=True, return_document=ReturnDocument.AFTER)
    return doc["hits"] <= limit
