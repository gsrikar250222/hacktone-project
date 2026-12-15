"""Routes each inbound WhatsApp message: global words (Menu, Language, Help, Cancel, STOP/START), first-contact
onboarding and number linking, confirmations and step-up, then the user's own role menu.

Identity rule: a WhatsApp number is linked to a Panta Mitra user only after proof (an SMS code through the
existing OTP endpoints, or a code shown in the signed-in app). The role always comes from the user record.
Picking "Farmer" or "FPO Member" in the chat only decides which registration to start; FPO roles are granted
by an FPO administrator in the dashboard, never here.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from ..config import get_settings
from ..integrations.sms import get_sms
from ..models import User, WaContact, WaMessage, utcnow
from ..services.audit import audit
from ..services.ratelimit import hit
from . import buyer, farmer, fpo, transporter
from .core import CODE_RE, Ctx, Inbound, check_code, issue_code
from .flow import OPS
from .texts import LANG_BUTTONS

log = logging.getLogger("harvest.whatsapp")

MODULES = {"farmer": farmer, "buyer": buyer, "transporter": transporter, "fpo": fpo}
ROLE_MODULE = {"farmer": "farmer", "buyer": "buyer", "transporter": "transporter", "fpo_admin": "fpo",
               "fpo_staff": "fpo", "super_admin": "fpo"}
WORDS = {
    "menu": {"menu", "hi", "hello", "hey", "namaste", "namaskaram", "start over", "0", "మెనూ", "నమస్కారం", "హాయ్"},
    "lang": {"language", "lang", "bhasha", "భాష"},
    "help": {"help", "sahayam", "సహాయం", "?"},
    "cancel": {"cancel", "rattu", "రద్దు"},
    "stop": {"stop", "unsubscribe", "stop all", "ఆపు"},
    "start": {"start", "subscribe"},
}
_locks: dict[str, asyncio.Lock] = {}


def _word(text: str) -> str | None:
    low = text.strip().lower().strip("!.")
    return next((k for k, v in WORDS.items() if low in v), None)


async def contact_for(wa_id: str, profile_name: str | None = None) -> WaContact:
    c = await WaContact.find_one(WaContact.waId == wa_id)
    if c is None:
        c = WaContact(waId=wa_id, phone=f"+{wa_id}", profileName=profile_name)
        try:
            await c.insert()
        except Exception:  # two first messages at once: the other insert won
            c = await WaContact.find_one(WaContact.waId == wa_id)
    return c


async def handle(ib: Inbound) -> None:
    """Process one inbound message. Messages from one number are handled one at a time, in order."""
    lock = _locks.setdefault(ib.wa_id, asyncio.Lock())
    async with lock:
        await _handle(ib)
    if not lock.locked() and len(_locks) > 5000:
        _locks.pop(ib.wa_id, None)


async def _handle(ib: Inbound) -> None:
    contact = await contact_for(ib.wa_id, ib.profile_name)
    contact.lastInboundAt = utcnow()
    if ib.profile_name:
        contact.profileName = ib.profile_name
    user = await User.get(contact.userId) if contact.userId else None
    ctx = Ctx(contact=contact, user=user, inbound=ib)
    try:
        if not await hit("wa_in", ib.wa_id, get_settings().whatsapp_messages_per_minute, 60):
            if not await hit("wa_slow", ib.wa_id, 1, 60):  # say "slow down" once per minute, then stay silent
                return
            await ctx.say(ctx.t("slow_down"))
            return
        await route(ctx)
    finally:
        await contact.save()


async def route(ctx: Ctx) -> None:
    ib, c = ctx.inbound, ctx.contact
    word = _word(ib.text) if ib.kind == "text" else None
    if word == "stop":
        c.optedOut, c.optedOutAt = True, utcnow()
        ctx.clear()
        await audit(c.userId, "whatsapp.opted_out", "wa_contacts", c.id)
        await ctx.say(ctx.t("opted_out"))
        return
    if word == "start" and c.optedOut:
        c.optedOut, c.optedOutAt = False, None
        await audit(c.userId, "whatsapp.opted_in", "wa_contacts", c.id)
        await ctx.say(ctx.t("opted_in"))
        return
    if c.optedOut:
        await ctx.say(ctx.t("still_opted_out"))
        return
    if word == "help":
        await ctx.say(ctx.t("help"))
        return
    if word == "lang" or (ib.kind == "reply" and ib.reply_id == "sys:lang"):
        c.flow, c.step = ("onboard", "lang") if ctx.user is None else ("lang", None)
        await ctx.buttons(ctx.t("welcome"), LANG_BUTTONS)
        return
    if ib.kind == "reply" and (ib.reply_id or "").startswith("lang:"):
        await _set_language(ctx, ib.reply_id.split(":", 1)[1])
        return
    if word == "cancel":
        ctx.clear()
        await ctx.say(ctx.t("cancelled"))
        return

    # ── not linked yet ──
    if ctx.user is None:
        await _onboard(ctx, word)
        return
    if ctx.user.status != "active":
        await ctx.say(ctx.t("suspended"))
        return
    if word == "menu":
        ctx.clear()
        await show_menu(ctx)
        return

    # ── confirmations and step-up ──
    if ib.kind == "reply" and (ib.reply_id or "").split(":")[0] in ("ok", "no"):
        await _confirmation(ctx, ib.reply_id)
        return
    if c.flow == "stepup":
        await _stepup_code(ctx)
        return
    if c.flow == "onboard" and c.step == "role" and ib.kind == "reply" and (ib.reply_id or "").startswith("role:"):
        c.data["pendingRole"] = ib.reply_id.split(":", 1)[1]
        ctx.clear()
        await start_registration(ctx)
        return

    mod = _module(ctx)
    if mod is None:
        # No role yet: only the registration modules (farmer, buyer, transporter) can be in progress.
        reg = {"f": "farmer", "b": "buyer", "t": "transporter"}
        name = (c.flow or "").split(".")[0] if c.flow else reg.get((ib.reply_id or "").split(":")[0]) if ib.kind == "reply" else None
        mod = MODULES.get(name) if name in reg.values() else None
    if mod is None:
        await start_registration(ctx)
        return
    if ib.kind == "reply" and await mod.on_reply(ctx, ib.reply_id or ""):
        return
    if c.flow and c.flow.split(".")[0] == mod.NAME and await mod.on_input(ctx):
        return
    if await mod.on_free(ctx):
        return
    await show_menu(ctx)


def _module(ctx: Ctx):
    name = ROLE_MODULE.get(ctx.user.role or "")
    return MODULES.get(name) if name else None


async def show_menu(ctx: Ctx) -> None:
    mod = _module(ctx)
    if mod is None:
        await start_registration(ctx)
        return
    await mod.menu(ctx)


async def start_registration(ctx: Ctx) -> None:
    """Linked user without a role: start the registration for the role they picked, or ask."""
    role = ctx.contact.data.get("pendingRole")
    if role in ("farmer", "buyer", "transporter"):
        await MODULES[role].start_register(ctx)
        return
    if role == "fpo":
        await ctx.say(ctx.t("fpo_not_granted", phone=ctx.contact.phone))
        ctx.contact.data.pop("pendingRole", None)
        return
    await _ask_role(ctx)


async def _ask_role(ctx: Ctx) -> None:
    ctx.go("onboard", "role")
    await ctx.choose(ctx.t("who_are_you"), [("role:farmer", ctx.t("role_farmer"), None),
                                            ("role:buyer", ctx.t("role_buyer"), None),
                                            ("role:transporter", ctx.t("role_transporter"), None),
                                            ("role:fpo", ctx.t("role_fpo"), None)])


async def _set_language(ctx: Ctx, lang: str) -> None:
    if lang not in ("te", "en"):
        return
    c = ctx.contact
    c.language = lang
    if ctx.user is not None:
        if ctx.user.language != lang:
            await ctx.api("PATCH", "/api/v1/me", json={"language": lang})
            ctx.user.language = lang
        ctx.clear()
        await show_menu(ctx)
        return
    # first contact: an existing account is identified by its number; a new one picks a role first
    if await User.find_one(User.phone == c.phone):
        await _start_link(ctx)
    else:
        await _ask_role(ctx)


async def _onboard(ctx: Ctx, word: str | None) -> None:
    ib, c = ctx.inbound, ctx.contact
    m = CODE_RE.match(ib.text) if ib.kind == "text" else None
    if m and (c.step == "code" or ib.text.strip().lower().startswith("link")):
        await _verify_link(ctx, m.group(1), app_code=ib.text.strip().lower().startswith("link") or
                           c.data.get("linkVia") == "app")
        return
    if c.flow == "onboard" and c.step == "role" and ib.kind == "reply" and (ib.reply_id or "").startswith("role:"):
        c.data["pendingRole"] = ib.reply_id.split(":", 1)[1]
        await _start_link(ctx)
        return
    if c.flow == "onboard" and c.step == "code" and word != "menu":
        await ctx.say(ctx.t("link_code_wrong"))
        return
    c.flow, c.step = "onboard", "lang"
    await ctx.buttons(ctx.t("welcome"), LANG_BUTTONS)


async def _start_link(ctx: Ctx) -> None:
    c = ctx.contact
    if not get_settings().whatsapp_link_requires_sms_otp:
        # Meta delivered this message from this number (signed webhook), and the deployment accepts that alone.
        user = await User.find_one(User.phone == c.phone)
        if user is None:
            user = await User(phone=c.phone, language=c.language or "te").insert()
            await audit(user.id, "user.created", "users", user.id, after={"phone": user.phone, "via": "whatsapp"})
        await _complete_link(ctx, user, "whatsapp_number")
        return
    from .api import call
    r = await call(None, c.waId, "POST", "/api/v1/auth/otp/request", json={"phone": c.phone, "language": c.language or "te"})
    c.flow, c.step = "onboard", "code"
    if r.ok:
        c.data["linkVia"] = "sms"
        masked = c.phone[:3] + "•" * (len(c.phone) - 7) + c.phone[-4:]
        await ctx.say(ctx.t("link_sms_sent", phone=masked))
    else:
        c.data["linkVia"] = "app"
        await ctx.say(ctx.t("link_sms_failed"))


async def _verify_link(ctx: Ctx, code: str, app_code: bool) -> None:
    c = ctx.contact
    if app_code:
        res = await check_code(c.phone, "link_app", code)
        if res == "ok":
            user = await User.find_one(User.phone == c.phone)
            if user:
                await _complete_link(ctx, user, "app_code")
                return
            res = "expired"
        await ctx.say(ctx.t("link_code_wrong" if res == "wrong" else "link_code_expired"))
        if res == "expired":
            ctx.clear()
        return
    from .api import call
    r = await call(None, c.waId, "POST", "/api/v1/auth/otp/verify", json={"phone": c.phone, "code": code},
                   headers={"X-Client": "mobile"})
    if r.status == 400 and "Wrong" in r.detail:
        await ctx.say(ctx.t("link_code_wrong"))
        return
    if r.status == 403:
        ctx.clear()
        await ctx.say(ctx.t("suspended"))
        return
    if not r.ok:
        ctx.clear()
        await ctx.say(ctx.t("link_code_expired"))
        return
    # The OTP endpoint opened an app session we do not need: end it straight away.
    tokens = r.data
    await call(None, c.waId, "POST", "/api/v1/auth/logout", json={"refreshToken": tokens.get("refreshToken")},
               headers={"Authorization": f"Bearer {tokens['accessToken']}"})
    user = await User.find_one(User.phone == c.phone)
    await _complete_link(ctx, user, "sms_otp")


async def _complete_link(ctx: Ctx, user: User, method: str) -> None:
    c = ctx.contact
    if user.status != "active":
        ctx.clear()
        await ctx.say(ctx.t("suspended"))
        return
    # one number ↔ one contact: unlink any other contact pointing at this user (a changed WhatsApp number)
    await WaContact.get_pymongo_collection().update_many({"userId": user.id, "waId": {"$ne": c.waId}},
                                                         {"$set": {"userId": None, "linkedAt": None}})
    c.userId, c.linkedAt, c.linkMethod = user.id, utcnow(), method
    ctx.user = user
    if c.language and user.language != c.language:
        user.language = c.language
        await user.save()
    pending = c.data.get("pendingRole")
    c.flow = c.step = None
    c.data = {"pendingRole": pending} if pending else {}
    await audit(user.id, "whatsapp.linked", "wa_contacts", c.id, after={"method": method})
    await WaMessage.get_pymongo_collection().update_many({"waId": c.waId, "userId": None}, {"$set": {"userId": user.id}})
    if user.role is None:
        await ctx.say(ctx.t("linked_new"))
        await start_registration(ctx)
        return
    await ctx.say(ctx.t("linked_existing"))
    picked = {"farmer": "farmer", "buyer": "buyer", "transporter": "transporter", "fpo": "fpo"}.get(pending or "")
    if picked and ROLE_MODULE.get(user.role) != picked:
        await ctx.say(ctx.t("role_mismatch", role=user.role.replace("_", " ")))
    c.data.pop("pendingRole", None)
    await show_menu(ctx)


# ── confirmations, step-up ────────────────────────────────────────────────
async def _confirmation(ctx: Ctx, reply_id: str) -> None:
    kind, _, nonce = reply_id.partition(":")
    pending = ctx.contact.data.get("pending") or {}
    if not pending or pending.get("nonce") != nonce:
        await ctx.say(ctx.t("not_understood"))
        return
    if kind == "no":
        ctx.contact.data.pop("pending", None)
        ctx.clear()
        await ctx.say(ctx.t("cancelled"))
        return
    if pending.get("risk") == "high" and not _stepped_up(ctx):
        await _start_stepup(ctx)
        return
    await run_pending(ctx)


def _stepped_up(ctx: Ctx) -> bool:
    u = ctx.contact.stepUpUntil
    return bool(u and u > utcnow())


async def _start_stepup(ctx: Ctx) -> None:
    code = await issue_code(ctx.user.phone, "step_up", get_settings().whatsapp_step_up_minutes)
    try:
        text = (f"{code} is your Panta Mitra security code for an FPO action on WhatsApp. It expires in "
                f"{get_settings().whatsapp_step_up_minutes} minutes. Never share it.")
        await get_sms().send(ctx.user.phone, text, otp=code)
    except Exception as e:  # noqa: BLE001 — no SMS, no high-risk action on WhatsApp
        log.warning("step-up sms failed: %s", e)
        ctx.contact.data.pop("pending", None)
        await ctx.say(ctx.t("stepup_failed"))
        return
    ctx.contact.flow, ctx.contact.step = "stepup", "code"
    await ctx.say(ctx.t("stepup_sent"))


async def _stepup_code(ctx: Ctx) -> None:
    m = CODE_RE.match(ctx.inbound.text or "")
    if not m:
        await ctx.say(ctx.t("link_code_wrong"))
        return
    res = await check_code(ctx.user.phone, "step_up", m.group(1))
    if res == "wrong":
        await ctx.say(ctx.t("link_code_wrong"))
        return
    ctx.contact.flow = ctx.contact.step = None
    if res != "ok":
        ctx.contact.data.pop("pending", None)
        await ctx.say(ctx.t("link_code_expired"))
        return
    ctx.contact.stepUpUntil = utcnow() + timedelta(minutes=get_settings().whatsapp_step_up_minutes)
    await audit(ctx.user.id, "whatsapp.step_up", "wa_contacts", ctx.contact.id)
    await run_pending(ctx)


async def run_pending(ctx: Ctx) -> None:
    pending = ctx.contact.data.pop("pending", None) or {}
    fn = OPS.get(pending.get("op", ""))
    ctx.contact.flow = ctx.contact.step = None
    if fn is None:
        await ctx.say(ctx.t("not_understood"))
        return
    await fn(ctx, pending.get("args") or {})
