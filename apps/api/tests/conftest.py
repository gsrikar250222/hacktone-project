import os
import uuid

import pytest
import pytest_asyncio
from pymongo import MongoClient
from pymongo.errors import PyMongoError

MONGO_URI = os.environ.get("TEST_MONGODB_URI", "mongodb://localhost:27017/?directConnection=true")


def _mongo_up() -> bool:
    try:
        MongoClient(MONGO_URI, serverSelectionTimeoutMS=1500).admin.command("ping")
        return True
    except PyMongoError:
        return False


MONGO_UP = _mongo_up()
needs_mongo = pytest.mark.skipif(not MONGO_UP, reason=f"MongoDB not reachable at {MONGO_URI}")


@pytest_asyncio.fixture
async def db():
    """A fresh database per test, with validators + indexes + demo seed."""
    if not MONGO_UP:
        pytest.skip("MongoDB not reachable")
    from app import db as dbmod
    from scripts.seed import seed
    from scripts.setup_db import setup

    name = f"hr_test_{uuid.uuid4().hex[:8]}"
    database = await dbmod.connect(MONGO_URI, name, create_indexes=False)
    await setup(database)
    ids = await seed()
    yield database, ids
    await dbmod.client().drop_database(name)
    await dbmod.disconnect()
