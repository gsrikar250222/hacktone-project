"""Conversation plumbing: the normalised inbound message, the per-message context with send helpers, the
outbound log, and one-time codes (linking a number, FPO step-up)."""
from __future__ import annotations

import logging
import re
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from ..config import get_settings
from ..integrations import whatsapp as wa
from ..models import User, WaCode, WaContact, WaMessage, utcnow
from ..security import hash_otp, otp_matches
from . import api
from .texts import t

log = logging.getLogger("harvest.whatsapp")


@dataclass
class Inbound:
    wamid: str
    wa_id: str
    kind: str  # text | reply | audio | image | location | unsupported
    text: str = ""
    reply_id: str | None = None
    reply_title: str | None = None
    media_id: str | None = None
    mime: str | None = None
    caption: str | None = None
    lat: float | None = None
    lng: float | None = None
    profile_name: str | None = None
    raw_type: str = ""

    @classmethod
    def parse(cls, msg: dict, contacts: list[dict]) -> Inbound:
        wa_id = msg.get("from", "")
        name = next((c.get("profile", {}).get("name") for c in contacts if c.get("wa_id") == wa_id), None)
        base = dict(wamid=msg.get("id", ""), wa_id=wa_id, profile_name=(name or "")[:80] or None,
                    raw_type=msg.get("type", ""))
        typ = msg.get("type")
        if typ == "text":
            return cls(kind="text", text=(msg.get("text") or {}).get("body", "").strip(), **base)
        if typ == "interactive":
            it = msg.get("interactive") or {}
            rep = it.get("button_reply") or it.get("list_reply") or {}
            return cls(kind="reply", reply_id=rep.get("id"), reply_title=rep.get("title"), **base)
        if typ == "button":  # quick-reply button on a template
            b = msg.get("button") or {}
            return cls(kind="reply", reply_id=b.get("payload"), reply_title=b.get("text"), **base)
        if typ in ("audio", "voice"):
            a = msg.get(typ) or {}
            return cls(kind="audio", media_id=a.get("id"), mime=a.get("mime_type"), **base)
        if typ == "image":
            i = msg.get("image") or {}
            return cls(kind="image", media_id=i.get("id"), mime=i.get("mime_type"), caption=i.get("caption"), **base)
        if typ == "location":
            loc = msg.get("location") or {}
            return cls(kind="location", lat=loc.get("latitude"), lng=loc.get("longitude"), **base)
        return cls(kind="unsupported", **base)

    def summary(self) -> str:
        if self.kind == "text":
            # digits are masked: codes, prices and phone numbers never sit in the log
            return re.sub(r"\d", "•", self.text)[:200]
        if self.kind == "reply":
            return f"[{(self.reply_id or '').split(':')[0]}] {self.reply_title or ''}"[:200]
        return f"[{self.kind}]"


async def send(contact: WaContact, payload: dict, *, business_initiated: bool = False) -> str | None:
    """Send and log. Replies to the user are always allowed; business-initiated messages respect STOP."""
    if business_initiated and contact.optedOut:
        return None
    client = wa.get_wa_client()
    kind = payload.get("type", "")
    try:
        wamid = await client.send(payload)
    except wa.WhatsAppError as e:
        await WaMessage(direction="out", waId=contact.waId, userId=contact.userId, type=kind, status="failed",
                        error=str(e)[:300]).insert()
        log.warning("whatsapp send failed: %s", e)
        return None
    await WaMessage(direction="out", wamid=wamid, waId=contact.waId, userId=contact.userId, type=kind,
                    status="sent" if wamid else "skipped").insert()
    return wamid


@dataclass
class Ctx:
    contact: WaContact
    user: User | None
    inbound: Inbound | None = None
    sent: list[str] = field(default_factory=list)

    @property
    def lang(self) -> str:
        return self.contact.language or (self.user.language if self.user else None) or "te"

    def t(self, key: str, **kw) -> str:
        return t(self.lang, key, **kw)

    # ── sending ──
    async def say(self, text: str) -> None:
        await send(self.contact, wa.text_payload(self.contact.waId, text))

    async def buttons(self, body: str, buttons: list[tuple[str, str]], header: str | None = None) -> None:
        await send(self.contact, wa.buttons_payload(self.contact.waId, body, [wa.Button(i, ti) for i, ti in buttons[:3]],
                                                    header=header))

    async def choose(self, body: str, rows: list[tuple[str, str, str | None]], button: str | None = None,
                     section: str = "Options", header: str | None = None) -> None:
        if not rows:
            await self.say(self.t("empty"))
            return
        if len(rows) <= 3 and all(len(r[1]) <= wa.BUTTON_TITLE for r in rows) and not any(r[2] for r in rows):
            await self.buttons(body, [(r[0], r[1]) for r in rows], header=header)
            return
        await send(self.contact, wa.list_payload(
            self.contact.waId, body, button or self.t("choose"),
            [wa.Section(section, [wa.Row(i, ti, d) for i, ti, d in rows[: wa.MAX_ROWS]])], header=header))

    async def ask_location(self, body: str) -> None:
        await send(self.contact, wa.location_request_payload(self.contact.waId, body))

    async def image(self, link: str, caption: str | None = None) -> None:
        if link.startswith("https://"):  # Meta fetches the link itself; it must be public HTTPS
            await send(self.contact, wa.image_payload(self.contact.waId, link, caption))

    # ── state ──
    def go(self, flow: str | None, step: str | None = None, **data: Any) -> None:
        self.contact.flow, self.contact.step = flow, step
        if data:
            self.contact.data = {**self.contact.data, **data}

    def clear(self) -> None:
        self.contact.flow = self.contact.step = None
        keep = {k: v for k, v in self.contact.data.items() if k in ("pendingRole",)}
        self.contact.data = keep

    @property
    def d(self) -> dict:
        return self.contact.data

    # ── API ──
    async def api(self, method: str, path: str, **kw) -> api.ApiResult:
        return await api.call(self.user, self.contact.waId, method, path, **kw)

    async def fail(self, r: api.ApiResult) -> None:
        await self.say(self.t("api_error", detail=r.detail))


def new_id() -> str:
    return uuid.uuid4().hex[:20]


# ── one-time codes ────────────────────────────────────────────────────────
def _h(phone: str, purpose: str, code: str) -> str:
    return hash_otp(f"{phone}|{purpose}", code)


async def issue_code(phone: str, purpose: str, minutes: int = 10) -> str:
    code = f"{secrets.randbelow(1_000_000):06d}"
    col = WaCode.get_pymongo_collection()
    await col.update_one({"phone": phone, "purpose": purpose},
                         {"$set": {"codeHash": _h(phone, purpose, code), "attempts": 0,
                                   "expiresAt": utcnow() + timedelta(minutes=minutes)}}, upsert=True)
    return code


async def check_code(phone: str, purpose: str, code: str) -> str:
    """'ok' | 'wrong' | 'expired'. Five wrong tries burn the code."""
    doc = await WaCode.find_one(WaCode.phone == phone, WaCode.purpose == purpose)
    if doc is None or doc.expiresAt < utcnow() or doc.attempts >= get_settings().otp_max_attempts:
        if doc:
            await doc.delete()
        return "expired"
    if not otp_matches(f"{phone}|{purpose}", code, doc.codeHash):
        await WaCode.get_pymongo_collection().update_one({"_id": doc.id}, {"$inc": {"attempts": 1}})
        return "wrong"
    await doc.delete()
    return "ok"


CODE_RE = re.compile(r"^\s*(?:link\s+)?(\d{6})\s*$", re.I)
