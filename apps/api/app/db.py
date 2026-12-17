"""MongoDB connection + Beanie initialisation."""
from __future__ import annotations

from beanie import init_beanie
from pymongo import AsyncMongoClient

from .config import get_settings
from .models import ALL_DOCUMENTS

_client: AsyncMongoClient | None = None


async def connect(uri: str | None = None, db_name: str | None = None, *, create_indexes: bool = True):
    """Connect and initialise Beanie. Indexes are created idempotently (Beanie's default)."""
    global _client
    s = get_settings()
    _client = AsyncMongoClient(uri or s.mongodb_uri, appname="harvest-rescue-api", tz_aware=True,
                               serverSelectionTimeoutMS=5000)
    db = _client[db_name or s.mongodb_db]
    if create_indexes:
        await _migrate_indexes(db)
    await init_beanie(database=db, document_models=ALL_DOCUMENTS, skip_indexes=not create_indexes)
    return db


async def _migrate_indexes(db) -> None:
    """Indexes whose definition changed under the same field. users.phone_unique (every user had a phone)
    became phone_unique_v2 (partial: Google accounts may have no phone yet)."""
    from pymongo.errors import OperationFailure
    try:
        existing = await db["users"].index_information()
        if "phone_unique" in existing:
            await db["users"].drop_index("phone_unique")
    except OperationFailure:
        pass


def client() -> AsyncMongoClient:
    if _client is None:
        raise RuntimeError("MongoDB not connected")
    return _client


async def disconnect() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None
