"""WhatsApp Business Platform (Meta Cloud API) client. Official API only: no WhatsApp Web automation,
QR-login libraries or personal-account bots. Keys come only from env vars.

  none  WhatsApp is off: nothing is sent (the webhook still answers Meta's verification)
  mock  development and tests: every message is kept in memory and logged, nothing leaves the server
  meta  Meta WhatsApp Cloud API (graph.facebook.com/<version>/<phone-number-id>/messages)

Limits enforced here so a message is never rejected by Meta for its shape: reply buttons ≤ 3 with titles
≤ 20 characters, list rows ≤ 10 with titles ≤ 24 and descriptions ≤ 72, bodies ≤ 1024 (interactive) or
4096 (text). Business-initiated messages outside the 24-hour customer-service window must be templates.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from .http import http

log = logging.getLogger("harvest.whatsapp")

MAX_BUTTONS, BUTTON_TITLE = 3, 20
MAX_ROWS, ROW_TITLE, ROW_DESC, SECTION_TITLE = 10, 24, 72, 24
TEXT_MAX, INTERACTIVE_BODY = 4096, 1024
MAX_MEDIA_BYTES = 16 * 1024 * 1024  # WhatsApp's own audio/video limit; images are 5 MB


class WhatsAppError(RuntimeError):
    def __init__(self, msg: str, status: int | None = None, code: int | None = None) -> None:
        super().__init__(msg)
        self.status, self.code = status, code


def _clip(s: str, n: int) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def digits(phone: str) -> str:
    return phone.lstrip("+")


@dataclass
class Button:
    id: str
    title: str


@dataclass
class Row:
    id: str
    title: str
    description: str | None = None


@dataclass
class Section:
    title: str
    rows: list[Row] = field(default_factory=list)


def text_payload(to: str, body: str, preview_url: bool = False) -> dict:
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": digits(to), "type": "text",
            "text": {"body": _clip(body, TEXT_MAX), "preview_url": preview_url}}


def buttons_payload(to: str, body: str, buttons: list[Button], header: str | None = None,
                    footer: str | None = None) -> dict:
    if not 1 <= len(buttons) <= MAX_BUTTONS:
        raise ValueError(f"WhatsApp allows 1-{MAX_BUTTONS} reply buttons")
    inter: dict[str, Any] = {
        "type": "button", "body": {"text": _clip(body, INTERACTIVE_BODY)},
        "action": {"buttons": [{"type": "reply", "reply": {"id": b.id[:256], "title": _clip(b.title, BUTTON_TITLE)}}
                               for b in buttons]}}
    if header:
        inter["header"] = {"type": "text", "text": _clip(header, 60)}
    if footer:
        inter["footer"] = {"text": _clip(footer, 60)}
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": digits(to), "type": "interactive",
            "interactive": inter}


def list_payload(to: str, body: str, button: str, sections: list[Section], header: str | None = None,
                 footer: str | None = None) -> dict:
    rows = sum(len(s.rows) for s in sections)
    if not 1 <= rows <= MAX_ROWS:
        raise ValueError(f"WhatsApp lists hold 1-{MAX_ROWS} rows")
    inter: dict[str, Any] = {
        "type": "list", "body": {"text": _clip(body, INTERACTIVE_BODY)},
        "action": {"button": _clip(button, BUTTON_TITLE), "sections": [
            {"title": _clip(s.title, SECTION_TITLE),
             "rows": [{"id": r.id[:200], "title": _clip(r.title, ROW_TITLE),
                       **({"description": _clip(r.description, ROW_DESC)} if r.description else {})} for r in s.rows]}
            for s in sections if s.rows]}}
    if header:
        inter["header"] = {"type": "text", "text": _clip(header, 60)}
    if footer:
        inter["footer"] = {"text": _clip(footer, 60)}
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": digits(to), "type": "interactive",
            "interactive": inter}


def location_request_payload(to: str, body: str) -> dict:
    """Asks the user to share their location; WhatsApp shows a "Send location" button. Sharing is their choice."""
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": digits(to), "type": "interactive",
            "interactive": {"type": "location_request_message", "body": {"text": _clip(body, INTERACTIVE_BODY)},
                            "action": {"name": "send_location"}}}


def image_payload(to: str, link: str, caption: str | None = None) -> dict:
    img: dict[str, Any] = {"link": link}
    if caption:
        img["caption"] = _clip(caption, 1024)
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": digits(to), "type": "image",
            "image": img}


def template_payload(to: str, template: str, params: list[str], lang: str) -> dict:
    comps = [{"type": "body", "parameters": [{"type": "text", "text": _clip(p, 1000)} for p in params]}] if params else []
    return {"messaging_product": "whatsapp", "to": digits(to), "type": "template",
            "template": {"name": template, "language": {"code": lang}, "components": comps}}


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    """X-Hub-Signature-256: sha256=<hex HMAC of the raw request body with the app secret>."""
    if not header or not header.startswith("sha256="):
        return False
    want = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header[7:].strip().lower())


class WhatsAppClient(Protocol):
    name: str

    async def send(self, payload: dict) -> str | None: ...  # returns the message id (wamid)
    async def send_template(self, phone: str, template: str, params: list[str]) -> None: ...
    async def download_media(self, media_id: str) -> tuple[bytes, str]: ...
    async def mark_read(self, wamid: str) -> None: ...


class NoWhatsAppClient:
    name = "none"

    async def send(self, payload: dict) -> str | None:
        return None

    async def send_template(self, phone: str, template: str, params: list[str]) -> None:
        return None

    async def download_media(self, media_id: str) -> tuple[bytes, str]:
        raise WhatsAppError("WhatsApp is not configured")

    async def mark_read(self, wamid: str) -> None:
        return None


class MockWhatsApp:
    """Development and tests. `media` maps a media id to (bytes, mime) for simulated voice notes and photos."""

    name = "mock"

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.media: dict[str, tuple[bytes, str]] = {}
        self.read: list[str] = []
        self._n = 0

    async def send(self, payload: dict) -> str | None:
        self._n += 1
        self.sent.append(payload)
        kind = payload.get("type")
        preview = (payload.get("text") or {}).get("body") or \
            ((payload.get("interactive") or {}).get("body") or {}).get("text") or payload.get("template", {}).get("name")
        log.info("MOCK WhatsApp to ******%s [%s]: %s", payload.get("to", "")[-2:], kind, (preview or "")[:120])
        return f"wamid.mock.{self._n}"

    async def send_template(self, phone: str, template: str, params: list[str]) -> None:
        await self.send(template_payload(phone, template, params, "en"))

    async def download_media(self, media_id: str) -> tuple[bytes, str]:
        if media_id not in self.media:
            raise WhatsAppError("media not found", 404)
        return self.media[media_id]

    async def mark_read(self, wamid: str) -> None:
        self.read.append(wamid)

    # test helpers
    def texts(self, to: str | None = None) -> list[str]:
        out = []
        for p in self.sent:
            if to and p.get("to") != digits(to):
                continue
            if p["type"] == "text":
                out.append(p["text"]["body"])
            elif p["type"] == "interactive":
                out.append(p["interactive"]["body"]["text"])
            elif p["type"] == "template":
                out.append("template:" + p["template"]["name"])
            elif p["type"] == "image":
                out.append("image:" + p["image"].get("caption", ""))
        return out

    def last(self, to: str | None = None) -> dict:
        rows = [p for p in self.sent if not to or p.get("to") == digits(to)]
        return rows[-1]

    def option_ids(self, to: str | None = None) -> list[str]:
        p = self.last(to)
        inter = p.get("interactive") or {}
        if inter.get("type") == "button":
            return [b["reply"]["id"] for b in inter["action"]["buttons"]]
        if inter.get("type") == "list":
            return [r["id"] for s in inter["action"]["sections"] for r in s["rows"]]
        return []


class MetaCloudWhatsApp:
    """Meta WhatsApp Cloud API. Retries 429 and 5xx once after a short wait; other errors raise."""

    name = "meta"

    def __init__(self, phone_number_id: str, token: str, lang: str = "en", version: str = "v26.0",
                 client: httpx.AsyncClient | None = None) -> None:
        self.base = f"https://graph.facebook.com/{version}"
        self.url = f"{self.base}/{phone_number_id}/messages"
        self.token, self.lang, self.client = token, lang, client

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    async def _post(self, body: dict) -> dict:
        import asyncio
        for attempt in (0, 1):
            async with http(self.client, timeout=15) as c:
                r = await c.post(self.url, json=body, headers=self._h())
            if r.status_code < 400:
                return r.json() if r.content else {}
            if attempt == 0 and (r.status_code == 429 or r.status_code >= 500):
                await asyncio.sleep(1.5)
                continue
            err = (r.json().get("error") if r.content and r.headers.get("content-type", "").startswith("application/json")
                   else None) or {}
            raise WhatsAppError(f"whatsapp {r.status_code}: {err.get('message') or r.text[:200]}", r.status_code,
                                err.get("code"))
        raise WhatsAppError("unreachable")

    async def send(self, payload: dict) -> str | None:
        data = await self._post(payload)
        msgs = data.get("messages") or []
        return msgs[0].get("id") if msgs else None

    async def send_template(self, phone: str, template: str, params: list[str]) -> None:
        await self.send(template_payload(phone, template, params, self.lang))

    async def download_media(self, media_id: str) -> tuple[bytes, str]:
        """Two steps: GET /<media-id> gives a short-lived URL, then GET that URL with the same bearer token."""
        async with http(self.client, timeout=30) as c:
            r = await c.get(f"{self.base}/{media_id}", headers=self._h())
            if r.status_code != 200:
                raise WhatsAppError(f"media lookup {r.status_code}", r.status_code)
            meta = r.json()
            if int(meta.get("file_size") or 0) > MAX_MEDIA_BYTES:
                raise WhatsAppError("media too large", 413)
            url = meta.get("url") or ""
            if not url.startswith("https://"):
                raise WhatsAppError("media url missing")
            f = await c.get(url, headers=self._h())
        if f.status_code != 200:
            raise WhatsAppError(f"media download {f.status_code}", f.status_code)
        if len(f.content) > MAX_MEDIA_BYTES:
            raise WhatsAppError("media too large", 413)
        mime = (meta.get("mime_type") or f.headers.get("content-type") or "").split(";")[0].strip().lower()
        return f.content, mime

    async def mark_read(self, wamid: str) -> None:
        try:
            await self._post({"messaging_product": "whatsapp", "status": "read", "message_id": wamid})
        except WhatsAppError as e:  # a read receipt is a courtesy; never fail the conversation for it
            log.info("mark_read failed: %s", e)


_client: WhatsAppClient | None = None


def get_wa_client() -> WhatsAppClient:
    global _client
    if _client is None:
        from ..config import get_settings
        s = get_settings()
        if s.whatsapp_provider == "meta":
            if not (s.whatsapp_phone_number_id and s.whatsapp_access_token):
                raise RuntimeError("WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_ACCESS_TOKEN are required")
            _client = MetaCloudWhatsApp(s.whatsapp_phone_number_id, s.whatsapp_access_token, s.whatsapp_template_lang,
                                        s.whatsapp_graph_version)
        elif s.whatsapp_provider == "mock":
            _client = MockWhatsApp()
        else:
            _client = NoWhatsAppClient()
    return _client


def set_wa_client(c: WhatsAppClient | None) -> None:
    global _client
    _client = c
