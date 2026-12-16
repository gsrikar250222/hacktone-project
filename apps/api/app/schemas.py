"""Response models. Every id is a string; these drive the generated TypeScript types (packages/shared)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from beanie import Document
from pydantic import BaseModel, ConfigDict

from .models import (
    AiGrade,
    BuyerDocument,
    CostSettings,
    DeliveryProof,
    GeoPoint,
    GradePrices,
    PlanItem,
    PlanLine,
    RejectedBuyer,
    TrackPoint,
)
from .models.documents import BuyerType, CaseReason, CaseStatus


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    createdAt: datetime
    updatedAt: datetime
    isDemo: bool = False

    @classmethod
    def of(cls, doc: Document, **extra: Any):
        data = doc.model_dump(mode="json")
        data["id"] = str(doc.id)
        data.update(extra)
        return cls.model_validate(data)


class FarmerOut(Out):
    userId: str
    fpoId: str | None
    village: str
    mandal: str | None
    district: str
    state: str
    location: GeoPoint
    landAcres: float | None
    crops: list[str]
    experienceYears: int | None = None
    upiId: str | None
    bankVerified: bool
    kycStatus: str
    membershipStatus: str = "pending"
    name: str | None = None
    phone: str | None = None


class BuyerOut(Out):
    userId: str | None
    businessName: str
    type: BuyerType
    gstin: str | None
    fssaiLicence: str | None
    location: GeoPoint
    city: str
    acceptedCrops: list[str]
    acceptedGrades: list[str]
    receiveHours: float
    rating: float
    verified: bool
    status: str
    documents: list[BuyerDocument]


class OfferOut(Out):
    buyerId: str
    crop: str
    pricesPerKg: GradePrices
    capacityKg: float
    remainingKg: float
    validFrom: datetime
    validUntil: datetime
    status: str
    counter: dict[str, Any] | None = None


class CaseOut(Out):
    caseNo: str
    farmerId: str
    fpoId: str | None
    crop: str
    qtyKg: float
    reason: CaseReason
    voiceNoteUrl: str | None
    transcript: str | None
    transcriptSource: dict[str, Any] | None = None
    photos: list[str]
    aiGrade: AiGrade | None
    ripeness: str | None
    spoilageDeadline: datetime | None
    location: GeoPoint
    baselinePricePerKg: float | None
    baselineSource: dict[str, Any] | None
    status: CaseStatus
    activePlanId: str | None
    farmerName: str | None = None
    village: str | None = None
    activePlan: PlanOut | None = None
    triagedAt: datetime | None = None
    qtyWeighedKg: float | None = None
    needsFpoAttention: str | None = None
    variety: str | None = None
    harvestDate: str | None = None
    readyFrom: str | None = None
    packaging: str | None = None
    expectedPricePerKg: float | None = None
    minPricePerKg: float | None = None      # CaseOut is only served to the farmer, their FPO and super admin
    notes: str | None = None
    photoMeta: list[dict[str, Any]] = []    # [{url, kind}] signed
    extraction: dict[str, Any] | None = None
    confirmedAt: datetime | None = None
    verification: dict[str, Any] | None = None


class PlanOut(Out):
    caseId: str
    version: int
    trigger: str
    solver: str
    inputsSnapshot: dict[str, Any]
    lines: list[PlanLine]
    rejected: list[RejectedBuyer]
    unallocatedKg: float
    gross: float
    costs: float
    net: float
    baseline: float
    extra: float
    upliftPct: float
    feasible: bool
    status: str
    acceptedAt: datetime | None


class ShipmentOut(Out):
    planId: str
    caseId: str
    buyerId: str
    offerId: str | None
    transporterId: str | None
    vehicleNo: str | None
    kg: float
    items: list[PlanItem]
    pickupAt: datetime | None
    eta: datetime | None
    status: str
    buyerConfirmed: bool
    cancelReason: str | None
    deliveryProof: DeliveryProof | None
    tracking: list[TrackPoint]
    buyerName: str | None = None
    caseNo: str | None = None
    confirmBy: datetime | None = None
    bookedAt: datetime | None = None
    pickupWeighed: dict[str, int] | None = None
    handoverStatus: str | None = None              # awaiting_ack | acknowledged | auto_acknowledged | disputed | decided
    disputeWindowEndsAt: datetime | None = None
    pickupPhotos: list[str] = []                   # signed URLs of the weigh-step photos

    @classmethod
    def of(cls, doc: Document, **extra: Any):
        from .integrations.storage import sign_key
        h = getattr(doc, "handover", None) or {}
        extra.setdefault("pickupPhotos", [u for u in (sign_key(k) for k in (getattr(doc, "pickupPhotos", None) or [])) if u])
        extra.setdefault("handoverStatus", h.get("status"))
        extra.setdefault("disputeWindowEndsAt", h.get("windowEndsAt"))
        return super().of(doc, **extra)


class FpoSettingsOut(BaseModel):
    fpoId: str
    name: str
    settings: CostSettings


CaseOut.model_rebuild()
