"""Fraud and anomaly review for FPO staff. Flags inform people; they never act on their own."""
from __future__ import annotations

from typing import Literal

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..deps import FPO_ROLES, client_ip, require_roles
from ..models import AnomalyFlag, User, utcnow
from ..services.audit import audit
from ..services.ratelimit import hit

router = APIRouter(prefix="/api/v1/fpo/anomalies", tags=["fpo"])
NOTE = ("Flags are signals for review, not verdicts. They never change plans, statuses, reliability or money; "
        "any action is a separate step you take with the usual tools.")


def _fpo(user: User, fpoId: PydanticObjectId | None) -> PydanticObjectId:
    fpo_id = fpoId if user.role == "super_admin" and fpoId else user.fpoId
    if fpo_id is None:
        raise HTTPException(403, "No FPO assigned to this account" if user.role != "super_admin" else "Pass fpoId")
    return fpo_id


def _out(f: AnomalyFlag) -> dict:
    return {"id": str(f.id), "rule": f.rule, "subjectType": f.subjectType, "subjectId": f.subjectId,
            "subjectLabel": f.subjectLabel, "score": f.score, "severity": f.severity, "title": f.title,
            "explanation": f.explanation, "evidence": f.evidence, "active": f.active, "status": f.status,
            "firstSeenAt": f.firstSeenAt.isoformat(), "lastSeenAt": f.lastSeenAt.isoformat(),
            "reviewNote": f.reviewNote, "reviewedAt": f.reviewedAt.isoformat() if f.reviewedAt else None}


@router.post("/scan")
async def run_scan(request: Request, user: User = Depends(require_roles(*FPO_ROLES)),
                   fpoId: PydanticObjectId | None = None):
    from ..services.anomaly import scan
    fpo_id = _fpo(user, fpoId)
    if not await hit("anomaly_scan", str(fpo_id), 6, 60):
        raise HTTPException(429, "A scan just ran; wait a minute")
    report = await scan(fpo_id)
    await audit(user.id, "anomalies.scanned", "anomaly_flags", str(fpo_id), after=report, ip=client_ip(request))
    return {**report, "note": NOTE}


@router.get("")
async def list_flags(user: User = Depends(require_roles(*FPO_ROLES)), fpoId: PydanticObjectId | None = None,
                     status: Literal["open", "reviewed_ok", "confirmed", "dismissed", "all"] = "open",
                     rule: str | None = Query(None, max_length=40), activeOnly: bool = False):
    flt: dict = {"fpoId": _fpo(user, fpoId)}
    if status != "all":
        flt["status"] = status
    if rule:
        flt["rule"] = rule
    if activeOnly:
        flt["active"] = True
    rows = await AnomalyFlag.find(flt).sort([("score", -1), ("lastSeenAt", -1)]).limit(200).to_list()
    counts: dict[str, int] = {}
    for f in await AnomalyFlag.find({"fpoId": flt["fpoId"], "status": "open"}).to_list():
        counts[f.severity] = counts.get(f.severity, 0) + 1
    return {"flags": [_out(f) for f in rows], "openBySeverity": counts, "note": NOTE}


class ReviewIn(BaseModel):
    decision: Literal["reviewed_ok", "confirmed", "dismissed", "open"]
    note: str = Field(min_length=5, max_length=500)


@router.post("/{flag_id}/review")
async def review(flag_id: PydanticObjectId, body: ReviewIn, request: Request,
                 user: User = Depends(require_roles("fpo_admin", "super_admin")), fpoId: PydanticObjectId | None = None):
    """Record a person's judgement. 'confirmed' records that staff believe it; it still changes nothing else."""
    f = await AnomalyFlag.find_one({"_id": flag_id, "fpoId": _fpo(user, fpoId)})
    if f is None:
        raise HTTPException(404, "Flag not found")
    before = {"status": f.status, "reviewNote": f.reviewNote}
    f.status, f.reviewNote, f.reviewedBy, f.reviewedAt = body.decision, body.note, user.id, utcnow()
    await f.save()
    await audit(user.id, f"anomaly.{body.decision}", "anomaly_flags", f.id, before,
                {"status": f.status, "reviewNote": f.reviewNote}, client_ip(request))
    return _out(f)
