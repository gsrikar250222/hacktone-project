"""Business-initiated WhatsApp messages: every in-app notification (services/notify.py) also goes to the user's
linked WhatsApp number, unless they sent STOP.

Inside the 24-hour customer-service window (the user wrote to us in the last 24 hours) we can send a normal
interactive message, e.g. a new buyer offer with Accept / Reject / View Details. Outside it WhatsApp only
allows pre-approved templates: the event's own template if it has one (buyers' `new_load`), else the generic
WHATSAPP_REENGAGE_TEMPLATE (title + body, with a button that reopens the chat). If neither exists the message
is not sent on WhatsApp; the in-app notification and push still are.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from ..config import get_settings
from ..integrations import whatsapp as wa
from ..models import Notification, User, WaContact, utcnow
from .core import Ctx, send

log = logging.getLogger("harvest.whatsapp")
WINDOW = timedelta(hours=24)


def channel_on() -> bool:
    return get_settings().whatsapp_provider in ("meta", "mock")


async def notify_user(user: User, type_: str, title: str, body: str, data: dict,
                      template: tuple[str, list[str]] | None = None) -> str:
    """Returns what happened: interactive | template | skipped:<why>."""
    contact = await WaContact.find_one(WaContact.userId == user.id)
    if contact is None or contact.optedOut:
        return "skipped:not_linked" if contact is None else "skipped:opted_out"
    in_window = bool(contact.lastInboundAt and utcnow() - contact.lastInboundAt < WINDOW)
    if in_window:
        await _interactive(contact, user, type_, title, body, data)
        return "interactive"
    s = get_settings()
    if template:
        await send(contact, wa.template_payload(contact.waId, template[0], template[1], s.whatsapp_template_lang),
                   business_initiated=True)
        return "template"
    if s.whatsapp_reengage_template:
        await send(contact, wa.template_payload(contact.waId, s.whatsapp_reengage_template, [title, body],
                                                s.whatsapp_template_lang), business_initiated=True)
        return "template"
    return "skipped:outside_window"


async def _interactive(contact: WaContact, user: User, type_: str, title: str, body: str, data: dict) -> None:
    ctx = Ctx(contact=contact, user=user)
    case_id, ship_id, pay_id = data.get("caseId"), data.get("shipmentId"), data.get("paymentId")
    if contact.optedOut:
        return
    if user.role == "farmer" and case_id and type_.startswith("plan.") and type_ != "plan.declined":
        from .farmer import _offer
        await _offer(ctx, case_id)  # "🎉 New buyer offer!" with Accept / Reject / View Details
        return
    text = f"*{title}*\n{body}"
    button = None
    if user.role == "farmer" and pay_id:
        button = (f"f:pay:{pay_id}", ctx.t("f_payments"))
    elif user.role == "farmer" and case_id:
        button = (f"f:case:{case_id}", ctx.t("details"))
    elif user.role == "buyer" and ship_id:
        button = (f"b:load:{ship_id}", ctx.t("b_orders"))
    elif user.role in ("fpo_admin", "fpo_staff") and case_id:
        button = (f"o:case:{case_id}", ctx.t("details"))
    if button:
        await send(contact, wa.buttons_payload(contact.waId, text, [wa.Button(*button)]), business_initiated=True)
    else:
        await send(contact, wa.text_payload(contact.waId, text), business_initiated=True)


async def deliver(user: User, type_: str, title: str, body: str, data: dict,
                  template: tuple[str, list[str]] | None = None) -> str:
    """Called in the background by notify(); never raises."""
    try:
        how = await notify_user(user, type_, title, body, data, template)
        if not how.startswith("skipped"):
            await Notification(userId=user.id, type="whatsapp." + type_, title=title, body=body[:500], channel="whatsapp",
                               sentAt=utcnow(), data={"via": how}).insert()
        return how
    except Exception as e:  # noqa: BLE001 — WhatsApp being down must never break the request that notified
        log.warning("whatsapp notify failed: %s", e)
        return "skipped:error"
