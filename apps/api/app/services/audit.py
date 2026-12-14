"""Append-only audit log: call on every state change."""
from __future__ import annotations

from typing import Any

from beanie import PydanticObjectId
from pydantic import BaseModel

from ..models import AuditLog

_SECRET_KEYS = {"codeHash", "tokenHash", "upiId"}


def _clean(v: Any) -> dict | None:
    if v is None:
        return None
    if isinstance(v, BaseModel):
        v = v.model_dump(mode="json")
    return {k: x for k, x in v.items() if k not in _SECRET_KEYS}


async def audit(actor_id: PydanticObjectId | None, action: str, entity: str, entity_id: Any,
                before: Any = None, after: Any = None, ip: str | None = None) -> None:
    await AuditLog(actorId=actor_id, action=action, entity=entity, entityId=str(entity_id),
                   before=_clean(before), after=_clean(after), ip=ip).insert()
