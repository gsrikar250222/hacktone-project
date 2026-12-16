"""In-app notification + realtime event + push, in one call."""
from __future__ import annotations

import asyncio
import logging

from beanie import PydanticObjectId

from ..integrations.push import get_push
from ..models import Notification, User, utcnow

log = logging.getLogger("harvest.notify")


async def notify(user_id: PydanticObjectId | None, type_: str, title: str, body: str, data: dict | None = None,
                 whatsapp: tuple[str, list[str]] | None = None) -> None:
    """`whatsapp` = (approved template name, body parameters) for buyers who have not linked WhatsApp. Users who
    linked WhatsApp get every notification there (app/whatsapp/outbound.py)."""
    if user_id is None:
        return
    user = await User.get(user_id)
    if user is None:
        return
    n = await Notification(userId=user_id, type=type_, title=title, body=body, data=data or {}, channel="push",
                           sentAt=utcnow()).insert()
    from ..realtime import emit
    await emit([f"user:{user_id}"], "notification", {"id": str(n.id), "type": type_, "title": title, "body": body,
                                                     "data": data or {}})
    from ..whatsapp.outbound import channel_on
    if channel_on() or (whatsapp and user.role == "buyer"):
        asyncio.create_task(_whatsapp_any(user, type_, title, body, data or {}, whatsapp))
    if user.deviceTokens:
        asyncio.create_task(get_push().send(user.deviceTokens, title, body, {"type": type_, **(data or {})}))


async def _whatsapp_any(user: User, type_: str, title: str, body: str, data: dict,
                        template: tuple[str, list[str]] | None) -> None:
    """Linked WhatsApp users get every notification on the WhatsApp channel (interactive inside the 24-hour
    window, a template outside it). Buyers who never linked WhatsApp still get the approved template."""
    from ..whatsapp.outbound import channel_on, deliver
    try:
        if channel_on():
            how = await deliver(user, type_, title, body, data, template)
            if how != "skipped:not_linked":
                return
    except Exception as e:  # noqa: BLE001
        log.warning("whatsapp channel failed: %s", e)
    if template and user.role == "buyer":
        await _whatsapp(user.id, user.phone, *template)


async def _whatsapp(user_id, phone: str, template: str, params: list[str]) -> None:
    from ..integrations.sms import NoWhatsApp, get_whatsapp
    wa = get_whatsapp()
    if isinstance(wa, NoWhatsApp):
        return
    try:
        await wa.send_template(phone, template, params)
        await Notification(userId=user_id, type="whatsapp." + template, title=template, body=" | ".join(params),
                           channel="whatsapp", sentAt=utcnow()).insert()
    except Exception as e:  # never fail the request because WhatsApp is down
        log.warning("whatsapp failed: %s", e)
