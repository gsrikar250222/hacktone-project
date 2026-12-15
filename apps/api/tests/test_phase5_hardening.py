"""Hardening: per-user write rate limits and phone masking in logs."""
import logging

import pytest
from beanie import PydanticObjectId

from app.config import get_settings
from app.observability import JsonFormatter, PhoneMaskFilter, mask_phones

from .conftest import needs_mongo
from .helpers import Api, staff_login


@pytest.mark.parametrize("raw", ["+919876543210", "919876543210", "9876543210", "+91 98765 43210", "09876543210"])
def test_phone_numbers_are_masked_to_last_two_digits(raw):
    out = mask_phones(f"whatsapp failed for {raw}: timeout")
    assert "987654" not in out and out.endswith("******10: timeout")


def test_non_phone_numbers_are_left_alone():
    for text in ("case HR-2026-000123", "amount 783600 paise", "otp 123456", "id 64f0c2a1b2c3d4e5f6a7b8c9"):
        assert mask_phones(text) == text


def test_log_filter_masks_message_args_and_exceptions():
    rec = logging.LogRecord("t", logging.WARNING, __file__, 1, "sms to %s failed", ("+919876543210",), None)
    assert PhoneMaskFilter().filter(rec) and rec.getMessage() == "sms to ******10 failed"
    try:
        raise RuntimeError("POST https://api.example/send?to=919876543210 500")
    except RuntimeError:
        import sys
        rec = logging.LogRecord("t", logging.ERROR, __file__, 1, "boom", None, sys.exc_info())
    assert "9876543210" not in JsonFormatter().format(rec)


@needs_mongo
async def test_writes_are_rate_limited_per_user_but_reads_are_not(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "writes_per_user_per_minute", 3)
    api = Api()
    async with api.client() as staff, api.client() as other:
        fpo = (await staff.get("/api/v1/fpos")).json()[0]
        await staff_login(api, staff, "+919855500011", PydanticObjectId(fpo["id"]))
        await staff_login(api, other, "+919855500012", PydanticObjectId(fpo["id"]))
        bogus = "/api/v1/fpo/farmers/64f0c2a1b2c3d4e5f6a7b8c9/membership"
        codes = [(await staff.post(bogus, json={"action": "approve"})).status_code for _ in range(4)]
        assert 429 not in codes[:3] and codes[3] == 429
        r = await staff.post(bogus, json={"action": "approve"})
        assert r.status_code == 429 and r.headers["retry-after"] == "60"
        assert (await staff.get("/api/v1/fpo/shipments")).status_code == 200
        assert (await other.post(bogus, json={"action": "approve"})).status_code != 429
