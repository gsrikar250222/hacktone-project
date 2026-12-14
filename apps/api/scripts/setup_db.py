"""Create every collection with its $jsonSchema validator, then all indexes (idempotent).

    uv run python -m scripts.setup_db            # uses MONGODB_URI / MONGODB_DB
"""
from __future__ import annotations

import asyncio

from pymongo.errors import CollectionInvalid

from app import db as dbmod
from app.models import ALL_DOCUMENTS
from app.schema_validation import mongo_validator


async def setup(database=None) -> list[str]:
    database = database if database is not None else await dbmod.connect(create_indexes=False)
    existing = set(await database.list_collection_names())
    done = []
    for model in ALL_DOCUMENTS:
        s = model.get_settings()
        name = s.name
        if s.timeseries:
            # MongoDB does not allow validators on time-series collections; the sync worker
            # validates every record with the MandiPrice Pydantic model before inserting.
            if name not in existing:
                await database.create_collection(name, timeseries=s.timeseries.to_dict())
            done.append(name)
            continue
        validator = mongo_validator(model)
        opts = {"validator": validator, "validationLevel": "strict", "validationAction": "error"}
        if name in existing:
            await database.command({"collMod": name, **opts})
        else:
            try:
                await database.create_collection(name, **opts)
            except CollectionInvalid:
                await database.command({"collMod": name, **opts})
        done.append(name)
    # Migration: offers used to be deleted by a TTL index on validUntil. Offers are evidence for plans and
    # disputes, so they now move to status "expired" instead (app.jobs.expire_offers).
    if "buyer_offers" in existing:
        idx = await (await database.buyer_offers.list_indexes()).to_list()
        if any(i["name"] == "ttl_validUntil" for i in idx):
            await database.buyer_offers.drop_index("ttl_validUntil")
    # Beanie creates the IndexModels declared on each Document (unique, 2dsphere, TTL, compound).
    from beanie import init_beanie
    await init_beanie(database=database, document_models=ALL_DOCUMENTS)
    return done


if __name__ == "__main__":
    names = asyncio.run(setup())
    print("Collections ready with validators + indexes:", ", ".join(names))
