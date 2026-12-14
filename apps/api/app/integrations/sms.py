"""SMS sending behind one interface. Real providers are added in Phase 6 (keys only in env vars)."""
from __future__ import annotations

import logging
from typing import Protocol

log = logging.getLogger("harvest.sms")


class SmsSender(Protocol):
    async def send(self, phone: str, text: str) -> None: ...


class ConsoleSms:
    """Development only: writes the message to the log. Refused in production by Settings.check_production."""

    async def send(self, phone: str, text: str) -> None:
        log.warning("DEV SMS to %s****: %s", phone[:-4], text)


class MemorySms:
    """Tests: keeps every message so a test can read the OTP."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    async def send(self, phone: str, text: str) -> None:
        self.sent.append((phone, text))


_sender: SmsSender | None = None


def get_sms() -> SmsSender:
    global _sender
    if _sender is None:
        from ..config import get_settings
        provider = get_settings().sms_provider
        if provider == "console":
            _sender = ConsoleSms()
        else:
            raise RuntimeError(f"SMS provider '{provider}' is not configured yet")
    return _sender


def set_sms(sender: SmsSender) -> None:
    global _sender
    _sender = sender
