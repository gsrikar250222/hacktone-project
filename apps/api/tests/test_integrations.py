"""Provider adapters, tested against httpx.MockTransport (no network, no keys)."""
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest

from app.integrations import agmarknet
from app.integrations.grading import SCHEMA, ClaudeGrader, normalise
from app.integrations.routing import OrsRouter, OsrmRouter
from app.integrations.sms import MetaWhatsApp, Msg91Sms, SmsError, TwilioSms
from app.integrations.stt import BhashiniStt, SttError, WhisperStt


def mock(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


# ── AGMARKNET ─────────────────────────────────────────────────────────────
ROW = {"state": "Andhra Pradesh", "district": "Chittoor", "market": "Madanapalle", "commodity": "Tomato",
       "variety": "Local", "grade": "FAQ", "arrival_date": "13/12/2026", "min_price": "300", "max_price": "600",
       "modal_price": "400"}


def test_parse_record_ok_and_rejects_bad_rows():
    p = agmarknet.parse_record(ROW)
    assert p["date"] == datetime(2026, 12, 13, tzinfo=UTC)
    assert (p["minPrice"], p["maxPrice"], p["modalPrice"]) == (300, 600, 400)
    assert p["meta"] == {"state": "Andhra Pradesh", "district": "Chittoor", "market": "Madanapalle",
                         "commodity": "Tomato", "variety": "Local"}
    assert agmarknet.parse_record({**ROW, "modal_price": "0"}) is None
    assert agmarknet.parse_record({**ROW, "modal_price": "900"}) is None  # outside min..max
    assert agmarknet.parse_record({**ROW, "arrival_date": "2026-12-13"}) is None


async def test_agmarknet_retries_timeouts_then_succeeds():
    calls = []

    def handler(r):
        calls.append(1)
        if len(calls) < 3:
            raise httpx.ReadTimeout("slow", request=r)
        return httpx.Response(200, json={"total": 1, "records": [ROW]})

    rows = await agmarknet.fetch("k", "res", "Andhra Pradesh", "Tomato", mock(handler), retries=3, backoff_s=0)
    assert len(calls) == 3 and len(rows) == 1 and rows[0]["modalPrice"] == 400


async def test_agmarknet_gives_up_with_a_named_cause():
    def handler(r):
        raise httpx.ReadTimeout("", request=r)

    with pytest.raises(agmarknet.PriceFeedError, match="unreachable after 2 attempts: ReadTimeout"):
        await agmarknet.fetch("k", "res", "Andhra Pradesh", "Tomato", mock(handler), retries=2, backoff_s=0)


async def test_agmarknet_does_not_retry_a_bad_key():
    calls = []

    def handler(r):
        calls.append(1)
        return httpx.Response(403, json={"error": "Key not authorised"})

    with pytest.raises(agmarknet.PriceFeedError, match="403"):
        await agmarknet.fetch("k", "res", "Andhra Pradesh", "Tomato", mock(handler), retries=3, backoff_s=0)
    assert len(calls) == 1


def test_describe_names_empty_exceptions():
    assert agmarknet.describe(httpx.ReadTimeout("")) == "ReadTimeout"
    assert agmarknet.describe(ValueError("bad")) == "ValueError: bad"

    assert agmarknet.parse_record({**ROW, "max_price": "NR"}) is None


async def test_fetch_paginates_and_rechecks_filters():
    calls = []

    def handler(req: httpx.Request):
        calls.append(dict(req.url.params))
        off = int(req.url.params["offset"])
        if off == 0:
            rows = [ROW] * 999 + [{**ROW, "state": "Kerala"}]  # a row the filter should have excluded
        else:
            rows = [{**ROW, "market": "Kolar"}]
        return httpx.Response(200, json={"total": 1001, "records": rows})

    rows = await agmarknet.fetch("k", "res", "Andhra Pradesh", "Tomato", mock(handler))
    assert len(rows) == 1000 and all(r["meta"]["state"] == "Andhra Pradesh" for r in rows)
    assert calls[0]["api-key"] == "k" and calls[0]["filters[commodity]"] == "Tomato" and len(calls) == 2


async def test_fetch_raises_on_http_error():
    with pytest.raises(agmarknet.PriceFeedError):
        await agmarknet.fetch("bad", "res", "AP", "Tomato", mock(lambda r: httpx.Response(403, text="key")))


# ── SMS / WhatsApp ────────────────────────────────────────────────────────
async def test_msg91_otp_and_flow():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json={"type": "success"})

    s = Msg91Sms("AUTH", "OTP_T", "FLOW_T", client=mock(handler))
    await s.send("+919876543210", "Your code is 123456", otp="123456")
    await s.send("+919876543210", "Hello")
    assert seen[0].url.path == "/api/v5/otp" and seen[0].url.params["mobile"] == "919876543210"
    assert seen[0].url.params["otp"] == "123456" and seen[0].headers["authkey"] == "AUTH"
    body = json.loads(seen[1].content)
    assert body["template_id"] == "FLOW_T" and body["recipients"][0]["message"] == "Hello"


async def test_msg91_error_is_raised():
    s = Msg91Sms("AUTH", "T", client=mock(lambda r: httpx.Response(200, json={"type": "error", "message": "no"})))
    with pytest.raises(SmsError):
        await s.send("+919876543210", "x", otp="1")


async def test_twilio_posts_form():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(201, json={"sid": "SM1"})

    await TwilioSms("AC1", "tok", "+15550001111", client=mock(handler)).send("+919876543210", "hi")
    assert seen[0].url.path == "/2010-04-01/Accounts/AC1/Messages.json"
    assert b"To=%2B919876543210" in seen[0].content and seen[0].headers["authorization"].startswith("Basic ")


async def test_whatsapp_template():
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"messages": [{"id": "x"}]})

    await MetaWhatsApp("123", "tok", client=mock(handler)).send_template("+919876543210", "new_load",
                                                                          ["HR-1041", "300", "Tomato"])
    t = seen[0]["template"]
    assert seen[0]["to"] == "919876543210" and t["name"] == "new_load"
    assert [p["text"] for p in t["components"][0]["parameters"]] == ["HR-1041", "300", "Tomato"]


# ── speech-to-text ────────────────────────────────────────────────────────
async def test_whisper_compatible():
    def handler(req):
        assert req.url.path == "/v1/audio/transcriptions" and b'name="language"' in req.content
        return httpx.Response(200, json={"text": " 1000 కిలోల టమాటా "})

    t = await WhisperStt("https://stt.example/v1", "k", "whisper-1", mock(handler)).transcribe(b"x", "audio/m4a")
    assert t.text == "1000 కిలోల టమాటా" and t.provider == "whisper"


async def test_bhashini_pipeline():
    def handler(req):
        body = json.loads(req.content)
        assert body["pipelineTasks"][0]["config"]["language"]["sourceLanguage"] == "te"
        assert req.headers["authorization"] == "KEY"
        return httpx.Response(200, json={"pipelineResponse": [{"output": [{"source": "టమాటా"}]}]})

    t = await BhashiniStt("https://b/x", "KEY", "svc", mock(handler)).transcribe(b"x", "audio/wav")
    assert t.text == "టమాటా"
    with pytest.raises(SttError):
        await BhashiniStt("https://b/x", "KEY", None, mock(lambda r: httpx.Response(200, json={}))).transcribe(
            b"x", "audio/wav")


# ── routing ───────────────────────────────────────────────────────────────
async def test_osrm_table_and_fallback():
    def handler(req):
        assert req.url.path.startswith("/table/v1/driving/78.500000,13.550000;")
        return httpx.Response(200, json={"code": "Ok", "distances": [[0, 41234.0, None]]})

    km = await OsrmRouter("https://osrm", mock(handler)).road_km({"lat": 13.55, "lng": 78.5},
                                                                 [{"lat": 13.6, "lng": 78.6}, {"lat": 0, "lng": 0}])
    assert km == [41.2, None]
    down = await OsrmRouter("https://osrm", mock(lambda r: httpx.Response(500))).road_km(
        {"lat": 1, "lng": 1}, [{"lat": 2, "lng": 2}])
    assert down == [None]


async def test_ors_matrix():
    km = await OrsRouter("k", mock(lambda r: httpx.Response(200, json={"distances": [[12.345]]}))).road_km(
        {"lat": 1, "lng": 1}, [{"lat": 2, "lng": 2}])
    assert km == [12.3]


# ── photo grading ─────────────────────────────────────────────────────────
def test_normalise_rejects_nonsense():
    assert normalise({"usable": False, "A": 50, "B": 30, "C": 20, "confidence": 1, "notes": ""}, "m") is None
    assert normalise({"usable": True, "A": 10, "B": 10, "C": 10, "confidence": 1, "notes": ""}, "m") is None
    g = normalise({"usable": True, "A": 51, "B": 30, "C": 21, "confidence": 1.4, "notes": "ok"}, "m")
    assert round(g.A + g.B + g.C, 1) == 100 and g.confidence == 1


class FakeMessages:
    def __init__(self, response):
        self.response, self.kwargs = response, None

    async def create(self, **kw):
        self.kwargs = kw
        return self.response


def fake_client(stop_reason="end_turn", text=None):
    content = [SimpleNamespace(type="text", text=text)] if text else []
    resp = SimpleNamespace(stop_reason=stop_reason, content=content, model="claude-opus-5-5", stop_details=None)
    msgs = FakeMessages(resp)
    return SimpleNamespace(beta=SimpleNamespace(messages=msgs)), msgs


async def test_claude_grader_request_and_result():
    client, msgs = fake_client(text=json.dumps({"usable": True, "A": 55, "B": 30, "C": 15, "confidence": 0.8,
                                                "notes": "Mostly firm, some cracks."}))
    g = await ClaudeGrader("claude-opus-5-5", client).grade([(b"\xff\xd8\xff..", "image/jpeg")], "Tomato")
    assert (g.A, g.B, g.C, g.confidence, g.model) == (55, 30, 15, 0.8, "claude-opus-5-5")
    kw = msgs.kwargs
    assert kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default"
    assert kw["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert kw["messages"][0]["content"][0]["source"]["media_type"] == "image/jpeg"


async def test_claude_grader_refusal_returns_none():
    client, _ = fake_client(stop_reason="refusal")
    assert await ClaudeGrader("claude-opus-5-5", client).grade([(b"x", "image/png")], "Tomato") is None


def test_outbound_urls_are_not_logged():
    """httpx logs full URLs (with api-key query params) at INFO; setup_logging must keep that out."""
    import logging

    from app import observability
    root = logging.getLogger()
    handlers, level, configured = list(root.handlers), root.level, observability._configured
    observability._configured = False
    try:
        observability.setup_logging(False, "INFO")
    finally:
        root.handlers[:], observability._configured = handlers, configured
        root.setLevel(level)
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
    assert not logging.getLogger("httpcore").isEnabledFor(logging.INFO)
