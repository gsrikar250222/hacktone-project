"""Uploads, AI suggestions, price sync and routing against a real MongoDB."""
import asyncio
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.integrations.grading import FakeGrader, GradeResult, set_grader
from app.integrations.routing import FakeRouter, set_router
from app.integrations.sms import MemoryWhatsApp, set_whatsapp
from app.integrations.stt import FakeStt, set_stt
from app.models import AuditLog, Buyer, MandiPrice, RescueCase, User
from tests.conftest import needs_mongo
from tests.helpers import Api

pytestmark = needs_mongo
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200
CASE = {"confirmed": True, "crop": "Tomato", "qtyKg": 1000, "reason": "buyer_cancelled", "hoursLeft": 36}


async def _farmer(api, c, phone="+919822200001"):
    fpo = (await c.get("/api/v1/fpos")).json()[0]
    await api.farmer(c, phone, fpo["id"])


async def test_sos_with_voice_and_photo_suggestions(db):
    api = Api()
    set_stt(FakeStt("నా దగ్గర 1000 కిలోల టమాటా ఉంది"))
    grader = FakeGrader(GradeResult(60, 30, 10, 0.82, "claude-opus-5-5", "Mostly firm."))
    set_grader(grader)
    async with api.client() as c:
        await _farmer(api, c)
        v = await c.post("/api/v1/uploads/voice", files={"file": ("v.m4a", b"audio-bytes", "audio/m4a")},
                         data={"language": "te"})
        assert v.status_code == 201, v.text
        assert v.json()["transcript"] == "నా దగ్గర 1000 కిలోల టమాటా ఉంది"
        p = await c.post("/api/v1/uploads/photo", files={"file": ("p.jpg", JPEG, "image/jpeg")},
                         data={"crop": "Tomato"})
        assert p.status_code == 201, p.text
        assert p.json()["grade"]["A"] == 60 and grader.calls == 1

        # The farmer edits the transcript and corrects the grade before sending.
        r = await c.post("/api/v1/cases", json={"confirmed": True, **CASE, "transcript": "1000 kg tomato, buyer cancelled",
                                                "grade": {"A": 50, "B": 30, "C": 20},
                                                "voiceToken": v.json()["token"], "photoTokens": [p.json()["token"]]})
        assert r.status_code == 201, r.text
        case = r.json()
        g = case["aiGrade"]
        assert (g["A"], g["model"], g["confidence"], g["correctedByFarmer"]) == (50, "claude-opus-5-5", 0.82, True)
        assert g["suggested"] == {"A": 60, "B": 30, "C": 10}
        assert case["transcriptSource"]["editedByFarmer"] is True
        assert case["transcriptSource"]["suggested"] == "నా దగ్గర 1000 కిలోల టమాటా ఉంది"
        # Signed URLs, not raw keys; the URL works and a tampered one does not.
        url = urlparse(case["photos"][0])
        q = parse_qs(url.query)
        ok = await c.get(url.path, params={"exp": q["exp"][0], "sig": q["sig"][0]})
        assert ok.status_code == 200 and ok.content == JPEG
        bad = await c.get(url.path, params={"exp": q["exp"][0], "sig": "0" * 64})
        assert bad.status_code == 404
        stored = await RescueCase.get(case["id"])
        assert stored.photos[0].startswith("uploads/") and stored.voiceNoteUrl.endswith(".m4a")


async def test_matching_grade_is_the_models_and_tokens_are_per_user(db):
    api = Api()
    set_grader(FakeGrader(GradeResult(60, 30, 10, 0.9, "claude-opus-5-5", "")))
    async with api.client() as c, api.client() as other:
        await _farmer(api, c)
        p = (await c.post("/api/v1/uploads/photo", files={"file": ("p.jpg", JPEG, "image/jpeg")})).json()
        r = await c.post("/api/v1/cases", json={"confirmed": True, **CASE, "grade": {"A": 60, "B": 30, "C": 10},
                                                "photoTokens": [p["token"]]})
        assert r.json()["aiGrade"]["correctedByFarmer"] is False
        await _farmer(api, other, "+919822200002")
        r = await other.post("/api/v1/cases", json={"confirmed": True, **CASE, "photoTokens": [p["token"]]})
        assert r.status_code == 422


async def test_upload_validation(db):
    api = Api()
    async with api.client() as c:
        await _farmer(api, c)
        r = await c.post("/api/v1/uploads/photo", files={"file": ("p.jpg", b"not a jpeg", "image/jpeg")})
        assert r.status_code == 415
        r = await c.post("/api/v1/uploads/photo", files={"file": ("p.svg", b"<svg/>", "image/svg+xml")})
        assert r.status_code == 415
        r = await c.post("/api/v1/uploads/voice", files={"file": ("v.jpg", JPEG, "image/jpeg")})
        assert r.status_code == 415


async def test_photos_on_existing_case_and_transcript_edit(db):
    api = Api()
    set_grader(FakeGrader(GradeResult(70, 20, 10, 0.7, "claude-opus-5-5", "")))
    async with api.client() as c:
        await _farmer(api, c)
        case = (await c.post("/api/v1/cases", json=CASE)).json()
        r = await c.post(f"/api/v1/cases/{case['id']}/photos", files=[("files", ("a.jpg", JPEG, "image/jpeg"))])
        assert r.status_code == 200, r.text
        assert r.json()["aiGrade"]["A"] == 70 and len(r.json()["photos"]) == 1
        r = await c.patch(f"/api/v1/cases/{case['id']}/transcript", json={"transcript": "edited"})
        assert r.json()["transcript"] == "edited"
        assert await AuditLog.find(AuditLog.action == "case.photos_added").count() == 1


async def test_price_sync_stores_and_dedupes(db, monkeypatch):
    from app.config import get_settings
    from app.services.prices import sync_agmarknet
    monkeypatch.setattr(get_settings(), "data_gov_api_key", "k")
    monkeypatch.setattr(get_settings(), "agmarknet_states", ["Andhra Pradesh"])
    row = {"state": "Andhra Pradesh", "district": "Chittoor", "market": "Palamaner", "commodity": "Tomato",
           "variety": "Hybrid", "arrival_date": "13/12/2026", "min_price": "500", "max_price": "800",
           "modal_price": "650"}
    client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"total": 2, "records": [row, row]})))
    before = await MandiPrice.count()
    first = await sync_agmarknet(client)
    second = await sync_agmarknet(client)
    assert (first["fetched"], first["inserted"], second["inserted"]) == (2, 1, 0)
    assert await MandiPrice.count() == before + 1
    p = await MandiPrice.find_one(MandiPrice.meta.market == "Palamaner")
    assert p.source == "agmarknet" and p.modalPrice == 650 and p.ingestedAt


async def test_start_up_price_sync_runs_only_when_stale(db, monkeypatch):
    from datetime import timedelta

    from app import worker
    from app.config import get_settings
    from app.models import AuditLog, utcnow
    monkeypatch.setattr(get_settings(), "data_gov_api_key", "k")
    runs = []

    async def fake_sync():
        runs.append(1)
        await AuditLog(actorId=None, action="prices.synced", entity="mandi_prices", entityId="agmarknet",
                       after={}).insert()
        return {"fetched": 0, "inserted": 0, "errors": []}

    monkeypatch.setattr(worker, "sync_once", fake_sync)
    await AuditLog.find(AuditLog.action == "prices.synced").delete()
    assert await worker.catch_up_if_stale() is not None  # never synced
    assert await worker.catch_up_if_stale() is None  # just synced
    later = utcnow() + timedelta(hours=get_settings().price_sync_stale_hours + 1)
    assert await worker.catch_up_if_stale(now=later) is not None
    assert len(runs) == 2


async def test_road_distances_are_used_and_recorded(db):
    api = Api()
    async with api.client() as c:
        await _farmer(api, c)
        case = (await c.post("/api/v1/cases", json={"confirmed": True, **CASE, "grade": {"A": 50, "B": 30, "C": 20}})).json()
        plan = (await c.post(f"/api/v1/cases/{case['id']}/plan")).json()
        assert plan["net"] == 7836 and plan["inputsSnapshot"]["distanceMethod"].startswith("haversine")
        set_router(FakeRouter([2000.0] * 20))  # every buyer 2000 km by road → nobody reachable in time
        plan2 = (await c.post(f"/api/v1/cases/{case['id']}/plan")).json()
        assert plan2["inputsSnapshot"]["distanceMethod"] == "fake road distance"
        assert set(plan2["inputsSnapshot"]["distanceMethods"].values()) == {"fake"}
        assert plan2["feasible"] is False and plan2["lines"] == []


async def test_buyer_gets_whatsapp_on_new_load(db):
    api = Api()
    wa = MemoryWhatsApp()
    set_whatsapp(wa)
    for i, b in enumerate(await Buyer.find_all().to_list()):  # seeded buyers have no app account yet
        u = await User(phone=f"+9198333{i:05d}", name=b.businessName, role="buyer").insert()
        b.userId = u.id
        await b.save()
    async with api.client() as c:
        await _farmer(api, c)
        case = (await c.post("/api/v1/cases", json={"confirmed": True, **CASE, "grade": {"A": 50, "B": 30, "C": 20}})).json()
        await c.post(f"/api/v1/cases/{case['id']}/plan")
        await c.post(f"/api/v1/cases/{case['id']}/plans/1/accept")
    for _ in range(20):
        if wa.sent:
            break
        await asyncio.sleep(0.05)
    assert wa.sent and all(t == "new_load" and p[0] == case["caseNo"] for _, t, p in wa.sent)


@pytest.mark.parametrize("hour,expected", [(0, 3600), (1, 86400), (2, 82800)])
def test_worker_schedule(hour, expected):
    from datetime import UTC, datetime

    from app.worker import seconds_until
    assert seconds_until(1, datetime(2026, 12, 14, hour, tzinfo=UTC)) == expected
