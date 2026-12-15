"""Free-tier hosting: photos in GridFS, lifecycle jobs inside the API, production storage guard."""
import pytest

from app.config import Settings
from app.integrations.storage import MongoStorage, verify_local_signature

from .conftest import needs_mongo


@needs_mongo
async def test_mongo_storage_round_trip_and_signed_url(db):
    st = MongoStorage()
    await st.put("cases/abc/photo.jpg", b"\xff\xd8jpeg", "image/jpeg")
    await st.put("cases/abc/photo.jpg", b"\xff\xd8newer", "image/jpeg")
    assert await st.get("cases/abc/photo.jpg") == b"\xff\xd8newer"
    assert st.content_type("cases/abc/photo.jpg") == "image/jpeg"
    with pytest.raises(FileNotFoundError):
        await st.get("cases/abc/missing.jpg")
    url = st.signed_url("cases/abc/photo.jpg")
    q = dict(p.split("=") for p in url.split("?")[1].split("&"))
    assert verify_local_signature("cases/abc/photo.jpg", int(q["exp"]), q["sig"])


@pytest.mark.parametrize("backend,ok", [("mongo", True), ("s3", True), ("local", False), ("memory", False)])
def test_production_requires_durable_storage(backend, ok):
    s = Settings(env="production", jwt_secret="x" * 40, otp_pepper="y" * 40, sms_provider="msg91",
                 cors_origins=["https://dare-harvest-rescue.vercel.app"], storage_backend=backend)
    if ok:
        s.check_production()
    else:
        with pytest.raises(RuntimeError, match="STORAGE_BACKEND"):
            s.check_production()


async def test_api_lifespan_starts_jobs_only_when_asked(monkeypatch):
    import asyncio

    from app import main, worker
    started = []

    async def fake_jobs():
        started.append(True)
        await asyncio.sleep(3600)

    async def fake_relay():
        await asyncio.sleep(3600)

    async def noop(*a, **k):
        return None

    monkeypatch.setattr(worker, "run_forever", fake_jobs)
    monkeypatch.setattr(main.realtime, "relay_forever", fake_relay)
    monkeypatch.setattr(main.dbmod, "connect", noop)
    monkeypatch.setattr(main.dbmod, "disconnect", noop)
    for flag, expect in ((False, []), (True, [True])):
        started.clear()
        monkeypatch.setattr(main.get_settings(), "run_jobs_in_api", flag)
        async with main.lifespan(None):
            await asyncio.sleep(0)
        assert started == expect
