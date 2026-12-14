"""SMS and WhatsApp sending behind one interface. Keys come only from env vars (Render or a local .env).

Providers:
  console  development only: writes the message to the log (refused in production)
  msg91    India, DLT-registered templates (OTP API for login codes, Flow API for the rest)
  twilio   Programmable Messaging
WhatsApp (buyers): Meta WhatsApp Cloud API with pre-approved templates.
"""
from __future__ import annotations

import logging
from typing import Protocol

import httpx

from .http import http

log = logging.getLogger("harvest.sms")


class SmsError(RuntimeError):
    pass


class SmsSender(Protocol):
    async def send(self, phone: str, text: str, *, otp: str | None = None) -> None: ...


def _digits(phone: str) -> str:
    return phone.lstrip("+")


class ConsoleSms:
    """Development only: writes the message to the log. Refused in production by Settings.check_production."""

    async def send(self, phone: str, text: str, *, otp: str | None = None) -> None:
        log.warning("DEV SMS to ******%s: %s", phone[-2:], text)


class MemorySms:
    """Tests: keeps every message so a test can read the OTP."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    async def send(self, phone: str, text: str, *, otp: str | None = None) -> None:
        self.sent.append((phone, text))


class Msg91Sms:
    """MSG91 v5. A login code goes through the OTP API (template with ##OTP##); other texts through a Flow
    template that has one variable named `message`."""

    BASE = "https://control.msg91.com/api/v5"

    def __init__(self, auth_key: str, otp_template_id: str, flow_template_id: str | None = None,
                 client: httpx.AsyncClient | None = None) -> None:
        self.auth_key, self.otp_template_id, self.flow_template_id = auth_key, otp_template_id, flow_template_id
        self.client = client

    async def _post(self, path: str, **kw) -> dict:
        headers = {"authkey": self.auth_key, "accept": "application/json"}
        async with http(self.client) as c:
            r = await c.post(f"{self.BASE}{path}", headers=headers, **kw)
        data = r.json() if r.content else {}
        if r.status_code >= 400 or data.get("type") == "error":
            raise SmsError(f"msg91 {r.status_code}: {data.get('message', r.text[:200])}")
        return data

    async def send(self, phone: str, text: str, *, otp: str | None = None) -> None:
        if otp is not None:
            await self._post("/otp", params={"template_id": self.otp_template_id, "mobile": _digits(phone),
                                             "otp": otp})
            return
        if not self.flow_template_id:
            raise SmsError("MSG91 flow template is not configured")
        await self._post("/flow", json={"template_id": self.flow_template_id, "short_url": "0",
                                        "recipients": [{"mobiles": _digits(phone), "message": text}]})


class TwilioSms:
    def __init__(self, account_sid: str, auth_token: str, from_: str, client: httpx.AsyncClient | None = None) -> None:
        self.sid, self.token, self.from_ = account_sid, auth_token, from_
        self.client = client

    async def send(self, phone: str, text: str, *, otp: str | None = None) -> None:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.sid}/Messages.json"
        async with http(self.client) as c:
            r = await c.post(url, auth=(self.sid, self.token), data={"To": phone, "From": self.from_, "Body": text})
        if r.status_code >= 400:
            raise SmsError(f"twilio {r.status_code}: {r.text[:200]}")


# ── WhatsApp (buyers) ─────────────────────────────────────────────────────
class WhatsAppSender(Protocol):
    async def send_template(self, phone: str, template: str, params: list[str]) -> None: ...


class NoWhatsApp:
    async def send_template(self, phone: str, template: str, params: list[str]) -> None:
        return None


class MemoryWhatsApp:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, list[str]]] = []

    async def send_template(self, phone: str, template: str, params: list[str]) -> None:
        self.sent.append((phone, template, params))


class MetaWhatsApp:
    """WhatsApp Cloud API. Business-initiated messages must use a template approved in WhatsApp Manager."""

    def __init__(self, phone_number_id: str, token: str, lang: str = "en", client: httpx.AsyncClient | None = None,
                 version: str = "v21.0") -> None:
        self.url = f"https://graph.facebook.com/{version}/{phone_number_id}/messages"
        self.token, self.lang, self.client = token, lang, client

    async def send_template(self, phone: str, template: str, params: list[str]) -> None:
        body = {"messaging_product": "whatsapp", "to": _digits(phone), "type": "template",
                "template": {"name": template, "language": {"code": self.lang},
                             "components": [{"type": "body",
                                             "parameters": [{"type": "text", "text": p} for p in params]}]}}
        async with http(self.client) as c:
            r = await c.post(self.url, json=body, headers={"Authorization": f"Bearer {self.token}"})
        if r.status_code >= 400:
            raise SmsError(f"whatsapp {r.status_code}: {r.text[:200]}")


# ── factories ─────────────────────────────────────────────────────────────
_sender: SmsSender | None = None
_wa: WhatsAppSender | None = None


def _require(value: str | None, name: str) -> str:
    if not value:
        raise RuntimeError(f"{name} is not set")
    return value


def get_sms() -> SmsSender:
    global _sender
    if _sender is None:
        from ..config import get_settings
        s = get_settings()
        if s.sms_provider == "console":
            _sender = ConsoleSms()
        elif s.sms_provider == "msg91":
            _sender = Msg91Sms(_require(s.msg91_auth_key, "MSG91_AUTH_KEY"),
                               _require(s.msg91_otp_template_id, "MSG91_OTP_TEMPLATE_ID"), s.msg91_flow_template_id)
        elif s.sms_provider == "twilio":
            _sender = TwilioSms(_require(s.twilio_account_sid, "TWILIO_ACCOUNT_SID"),
                                _require(s.twilio_auth_token, "TWILIO_AUTH_TOKEN"),
                                _require(s.twilio_from, "TWILIO_FROM"))
        else:
            raise RuntimeError(f"Unknown SMS provider '{s.sms_provider}'")
    return _sender


def set_sms(sender: SmsSender) -> None:
    global _sender
    _sender = sender


def get_whatsapp() -> WhatsAppSender:
    global _wa
    if _wa is None:
        from ..config import get_settings
        s = get_settings()
        if s.whatsapp_provider == "meta":
            _wa = MetaWhatsApp(_require(s.whatsapp_phone_number_id, "WHATSAPP_PHONE_NUMBER_ID"),
                               _require(s.whatsapp_access_token, "WHATSAPP_ACCESS_TOKEN"), s.whatsapp_template_lang)
        else:
            _wa = NoWhatsApp()
    return _wa


def set_whatsapp(sender: WhatsAppSender) -> None:
    global _wa
    _wa = sender
