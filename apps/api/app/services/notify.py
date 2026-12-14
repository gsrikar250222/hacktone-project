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
    """`whatsapp` = (approved template name, body parameters); sent to buyers when WhatsApp is configured."""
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
    if whatsapp and user.role == "buyer":
        asyncio.create_task(_whatsapp(user.id, user.phone, *whatsapp))
    if user.deviceTokens:
        asyncio.create_task(get_push().send(user.deviceTokens, title, body, {"type": type_, **(data or {})}))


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
