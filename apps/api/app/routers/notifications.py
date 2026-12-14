from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..deps import current_user
from ..models import Notification, User, utcnow

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    id: str
    type: str
    title: str
    body: str
    data: dict
    readAt: str | None
    createdAt: str


def _out(n: Notification) -> NotificationOut:
    return NotificationOut(id=str(n.id), type=n.type, title=n.title, body=n.body, data=n.data,
                           readAt=n.readAt.isoformat() if n.readAt else None, createdAt=n.createdAt.isoformat())


@router.get("", response_model=list[NotificationOut])
async def list_notifications(user: User = Depends(current_user), unread: bool = False):
    flt: dict = {"userId": user.id}
    if unread:
        flt["readAt"] = None
    return [_out(n) for n in await Notification.find(flt).sort(-Notification.createdAt).limit(100).to_list()]


@router.post("/{notification_id}/read", response_model=NotificationOut)
async def read_one(notification_id: PydanticObjectId, user: User = Depends(current_user)):
    n = await Notification.find_one(Notification.id == notification_id, Notification.userId == user.id)
    if n is None:
        raise HTTPException(404, "Not found")
    if n.readAt is None:
        n.readAt = utcnow()
        await n.save()
    return _out(n)


@router.post("/read-all", status_code=204)
async def read_all(user: User = Depends(current_user)):
    await Notification.find(Notification.userId == user.id, Notification.readAt == None).update(  # noqa: E711
        {"$set": {"readAt": utcnow()}})
