import json
from pathlib import Path

import httpx
import pytest

from app.main import create_app

from .conftest import needs_mongo

DATA = json.loads((Path(__file__).parent / "fixtures" / "js_engine_demo.json").read_text())


@pytest.fixture
def app():
    return create_app(with_lifespan=False)


async def _client(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def test_healthz_and_security_headers(app):
    async with await _client(app) as c:
        r = await c.get("/healthz")
    assert r.json() == {"status": "ok"}
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"


async def test_engine_preview_matches_js(app):
    async with await _client(app) as c:
        r = await c.post("/api/v1/engine/preview",
                         json={"lot": DATA["lot"], "buyers": DATA["buyers"], "baselinePrice": 3})
    body = r.json()
    assert r.status_code == 200 and body["net"] == 7656 and body["baseline"] == 3000


async def test_engine_preview_validates_input(app):
    async with await _client(app) as c:
        r = await c.post("/api/v1/engine/preview", json={"lot": {**DATA["lot"], "qtyKg": -5}, "buyers": []})
    assert r.status_code == 422


@needs_mongo
async def test_prices_and_readyz(db, app):
    async with await _client(app) as c:
        assert (await c.get("/readyz")).status_code == 200
        r = await c.get("/api/v1/prices", params={"commodity": "Tomato", "market": "Madanapalle", "days": 7})
    items = r.json()["items"]
    assert [i["modalPrice"] for i in items] == [1100, 1000, 800, 700, 600, 500, 400]
    assert r.json()["lastUpdated"]


async def test_request_id_and_json_logs(caplog):
    import json
    import logging

    import httpx

    from app.main import create_app
    from app.observability import JsonFormatter
    app = create_app(with_lifespan=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://t") as c:
        with caplog.at_level(logging.INFO, logger="harvest.access"):
            r = await c.get("/api/v1/engine/preview", headers={"X-Request-ID": "abc-123"})
    assert r.headers["X-Request-ID"] == "abc-123"
    rec = next(x for x in caplog.records if x.name == "harvest.access")
    line = json.loads(JsonFormatter().format(rec))
    assert line["path"] == "/api/v1/engine/preview" and line["status"] == r.status_code and "ms" in line
