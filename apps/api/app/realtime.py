"""Realtime push over WebSockets.

Clients connect to `WS /ws`, then send `{"type": "auth", "token": "<access token>"}` as the first message
(browsers cannot set headers on a WebSocket). They join rooms: their user, their FPO, and their buyer
account. Events: plan.updated, buyer.cancelled, offer.created, shipment.updated.

Events are delivered to local sockets at once and also written to `realtime_events`; every other API
instance follows that collection with a MongoDB change stream and delivers to its own sockets, so a
farmer connected to instance B still gets a cancellation processed on instance A.
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
from collections import defaultdict
from typing import Any

import jwt
from beanie import PydanticObjectId
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .models import Buyer, Farmer, RealtimeEvent, RescueCase, RescuePlan, Shipment, User, utcnow
from .security import decode_access

log = logging.getLogger("harvest.realtime")
router = APIRouter()


class Hub:
    def __init__(self) -> None:
        self.rooms: dict[str, set[WebSocket]] = defaultdict(set)

    def join(self, ws: WebSocket, rooms: list[str]) -> None:
        for r in rooms:
            self.rooms[r].add(ws)

    def leave(self, ws: WebSocket) -> None:
        for members in self.rooms.values():
            members.discard(ws)

    async def emit(self, rooms: list[str], event: str, data: dict[str, Any]) -> int:
        msg = json.dumps({"event": event, "data": data, "at": utcnow().isoformat()}, default=str)
        targets = {ws for r in rooms for ws in self.rooms.get(r, ())}
        results = await asyncio.gather(*(ws.send_text(msg) for ws in targets), return_exceptions=True)
        for ws, res in zip(targets, results, strict=True):
            if isinstance(res, Exception):
                self.leave(ws)
        return len(targets)


hub = Hub()
_listeners: list = []  # test hooks: callables (rooms, event, data)
INSTANCE = secrets.token_hex(6)


async def emit(rooms: list[str], event: str, data: dict[str, Any]) -> None:
    for fn in _listeners:
        fn(rooms, event, data)
    await hub.emit(rooms, event, data)
    try:
        await RealtimeEvent(origin=INSTANCE, rooms=rooms, event=event, data=json.loads(json.dumps(data, default=str))).insert()
    except Exception as e:  # noqa: BLE001  (realtime must never break the request)
        log.warning("relay insert failed: %s", e)


async def relay_forever() -> None:
    """Follow realtime_events with a change stream (needs a replica set, which Atlas always is)."""
    backoff = 1
    while True:
        try:
            coll = RealtimeEvent.get_pymongo_collection()
            async with await coll.watch([{"$match": {"operationType": "insert", "fullDocument.origin": {"$ne": INSTANCE}}}]) as stream:
                backoff = 1
                async for change in stream:
                    doc = change["fullDocument"]
                    await hub.emit(doc["rooms"], doc["event"], doc["data"])
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.info("realtime relay unavailable (%s); retrying in %ss", type(e).__name__, backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)


async def _case_rooms(case: RescueCase) -> list[str]:
    rooms = [f"case:{case.id}"]
    farmer = await Farmer.get(case.farmerId)
    if farmer:
        rooms.append(f"user:{farmer.userId}")
    if case.fpoId:
        rooms.append(f"fpo:{case.fpoId}")
    return rooms


def _plan_summary(plan: RescuePlan) -> dict:
    return {"planId": str(plan.id), "caseId": str(plan.caseId), "version": plan.version, "trigger": plan.trigger,
            "net": plan.net, "baseline": plan.baseline, "feasible": plan.feasible, "status": plan.status}


async def publish_plan(case: RescueCase, plan: RescuePlan, previous: RescuePlan | None = None) -> None:
    data = _plan_summary(plan)
    if previous:
        data["previous"] = _plan_summary(previous)
    await emit(await _case_rooms(case), "plan.updated", data)


async def publish_accept(case: RescueCase, plan: RescuePlan, ships: list[Shipment]) -> None:
    await emit(await _case_rooms(case), "plan.updated", _plan_summary(plan))
    for s in ships:
        await emit([f"buyer:{s.buyerId}"], "shipment.updated",
                   {"shipmentId": str(s.id), "caseId": str(case.id), "caseNo": case.caseNo, "status": s.status,
                    "kg": s.kg})


async def rooms_for(user: User) -> list[str]:
    rooms = [f"user:{user.id}"]
    if user.fpoId and user.role in ("fpo_admin", "fpo_staff"):
        rooms.append(f"fpo:{user.fpoId}")
    if user.role == "super_admin":
        rooms.append("admin")
    if user.role == "buyer":
        b = await Buyer.find_one(Buyer.userId == user.id)
        if b:
            rooms += [f"buyer:{b.id}", "buyers"]
    return rooms


@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=10)
        claims = decode_access(str(first.get("token", "")))
        user = await User.get(PydanticObjectId(claims["sub"]))
        if user is None or user.status != "active":
            raise jwt.InvalidTokenError("inactive")
    except (TimeoutError, jwt.PyJWTError, ValueError, KeyError, WebSocketDisconnect):
        await ws.close(code=4401)
        return
    rooms = await rooms_for(user)
    hub.join(ws, rooms)
    await ws.send_json({"event": "ready", "data": {"rooms": rooms}})
    try:
        while True:
            msg = await ws.receive_json()
            if msg.get("type") == "ping":
                await ws.send_json({"event": "pong"})
            elif msg.get("type") == "watch_case" and msg.get("caseId"):
                from .services.cases import load_case_for
                try:
                    case = await load_case_for(user, PydanticObjectId(msg["caseId"]))
                    hub.join(ws, [f"case:{case.id}"])
                except Exception:  # noqa: BLE001
                    await ws.send_json({"event": "error", "data": {"message": "case not found"}})
    except WebSocketDisconnect:
        pass
    finally:
        hub.leave(ws)
