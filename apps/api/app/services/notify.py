"""In-app notification + realtime event + push, in one call."""
from __future__ import annotations

import asyncio

from beanie import PydanticObjectId

from ..integrations.push import get_push
from ..models import Notification, User, utcnow


async def notify(user_id: PydanticObjectId | None, type_: str, title: str, body: str, data: dict | None = None) -> None:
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
    if user.deviceTokens:
        asyncio.create_task(get_push().send(user.deviceTokens, title, body, {"type": type_, **(data or {})}))
