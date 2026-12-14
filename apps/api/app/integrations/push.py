"""Push notifications behind one interface. Expo push needs no API key; SMS/WhatsApp come in Phase 6."""
from __future__ import annotations

import logging
from typing import Protocol

import httpx

log = logging.getLogger("harvest.push")
EXPO_URL = "https://exp.host/--/api/v2/push/send"


class PushSender(Protocol):
    async def send(self, tokens: list[str], title: str, body: str, data: dict) -> None: ...


class ExpoPush:
    async def send(self, tokens: list[str], title: str, body: str, data: dict) -> None:
        msgs = [{"to": t, "title": title, "body": body, "data": data, "sound": "default", "priority": "high"}
                for t in tokens if t.startswith("ExponentPushToken")]
        if not msgs:
            return
        try:
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.post(EXPO_URL, json=msgs)
                r.raise_for_status()
        except httpx.HTTPError as e:  # never fail the request because push is down
            log.warning("expo push failed: %s", e)


class MemoryPush:
    def __init__(self) -> None:
        self.sent: list[tuple[list[str], str, str, dict]] = []

    async def send(self, tokens, title, body, data) -> None:
        self.sent.append((tokens, title, body, data))


_push: PushSender | None = None


def get_push() -> PushSender:
    global _push
    if _push is None:
        _push = ExpoPush()
    return _push


def set_push(p: PushSender) -> None:
    global _push
    _push = p
