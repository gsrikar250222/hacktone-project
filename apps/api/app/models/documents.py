"""Beanie documents for the `harvest_rescue` database (one class per collection)."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from beanie import Document, Granularity, PydanticObjectId, TimeSeriesConfig
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, GEOSPHERE, IndexModel

from .base import GeoPoint, TimestampedDocument, utcnow

E164 = Annotated[str, Field(pattern=r"^\+[1-9]\d{6,14}$")]
Grade = Literal["A", "B", "C"]
Role = Literal["farmer", "buyer", "transporter", "fpo_admin", "fpo_staff", "super_admin"]
BuyerType = Literal["retail", "hotel", "processor", "storage", "mandi", "exporter"]
CaseReason = Literal["buyer_cancelled", "price_crash", "unsold", "truck_breakdown", "other"]
CaseStatus = Literal["draft", "searching", "plan_ready", "accepted", "in_transit", "rescued",
                     "no_feasible_plan", "cancelled", "expired"]
MembershipStatus = Literal["pending", "approved", "rejected"]


# ── 1. users ──────────────────────────────────────────────────────────────
class User(TimestampedDocument):
    phone: E164 | None = None  # Google accounts add it on the profile step (contact number, not a login)
    email: str | None = Field(default=None, max_length=254)
    googleSub: str | None = Field(default=None, max_length=64)  # Google account id ("sub" claim)
    phoneVerified: bool = False  # True only when the number was proven with an SMS code
    name: str | None = Field(default=None, max_length=120)
    role: Role | None = None  # None until the user picks Farmer / Buyer on the role-select screen
    language: Literal["en", "te"] = "te"
    fpoId: PydanticObjectId | None = None
    status: Literal["active", "suspended"] = "active"
    lastLoginAt: datetime | None = None
    deviceTokens: list[str] = Field(default_factory=list)
    photoKey: str | None = Field(default=None, max_length=200)  # profile photo (storage key, served signed)

    class Settings(TimestampedDocument.Settings):
        name = "users"
        indexes = [
            IndexModel([("phone", ASCENDING)], unique=True, name="phone_unique_v2",
                       partialFilterExpression={"phone": {"$type": "string"}}),
            IndexModel([("googleSub", ASCENDING)], unique=True, name="google_sub_unique",
                       partialFilterExpression={"googleSub": {"$type": "string"}}),
            IndexModel([("email", ASCENDING)], name="email"),
            IndexModel([("role", ASCENDING), ("fpoId", ASCENDING)], name="role_fpo"),
        ]


# ── 2. farmers ────────────────────────────────────────────────────────────
class Farmer(TimestampedDocument):
    userId: PydanticObjectId
    fpoId: PydanticObjectId | None = None
    village: str
    mandal: str | None = None
    district: str
    state: str = "Andhra Pradesh"
    location: GeoPoint
    landAcres: float | None = Field(default=None, ge=0)
    crops: list[str] = Field(default_factory=list)
    experienceYears: int | None = Field(default=None, ge=0, le=80)
    # Joining an FPO is a request: the FPO approves it before the farmer's lots are planned with the FPO's
    # buyers (only enforced when the FPO runs staff-assisted mode, CostSettings.requireTriage).
    membershipStatus: MembershipStatus = "pending"
    membershipDecidedBy: PydanticObjectId | None = None
    upiId: str | None = None  # stored masked (e.g. ra****@okaxis); full value lives in the payments provider
    bankVerified: bool = False
    kycStatus: Literal["none", "pending", "verified", "rejected"] = "none"

    class Settings(TimestampedDocument.Settings):
        name = "farmers"
        indexes = [
            IndexModel([("location", GEOSPHERE)], name="location_2dsphere"),
            IndexModel([("fpoId", ASCENDING)], name="fpo"),
            IndexModel([("userId", ASCENDING)], unique=True, name="user_unique"),
        ]


# ── 3. buyers ─────────────────────────────────────────────────────────────
class BuyerDocument(BaseModel):
    kind: Literal["gstin", "fssai", "shop_licence", "other"]
    url: str
    uploadedAt: datetime = Field(default_factory=utcnow)


class Buyer(TimestampedDocument):
    userId: PydanticObjectId | None = None
    businessName: str = Field(max_length=160)
    type: BuyerType
    gstin: str | None = Field(default=None, pattern=r"^[0-9A-Z]{15}$")
    fssaiLicence: str | None = Field(default=None, pattern=r"^\d{14}$")
    location: GeoPoint
    city: str
    acceptedCrops: list[str] = Field(default_factory=list)
    acceptedGrades: list[Grade] = Field(default_factory=list)
    receiveHours: float = Field(ge=0, description="Hours the buyer needs to receive a load after arrival")
    rating: float = Field(default=0, ge=0, le=5)
    verified: bool = False
    verifiedBy: PydanticObjectId | None = None
    status: Literal["active", "suspended"] = "active"
    documents: list[BuyerDocument] = Field(default_factory=list)

    class Settings(TimestampedDocument.Settings):
        name = "buyers"
        indexes = [
            IndexModel([("location", GEOSPHERE)], name="location_2dsphere"),
            IndexModel([("type", ASCENDING)], name="type"),
            IndexModel([("verified", ASCENDING)], name="verified"),
        ]


# ── 4. buyer_offers (daily capacity) ──────────────────────────────────────
class GradePrices(BaseModel):
    A: float | None = Field(default=None, ge=0)
    B: float | None = Field(default=None, ge=0)
    C: float | None = Field(default=None, ge=0)


class BuyerOffer(TimestampedDocument):
    buyerId: PydanticObjectId
    crop: str
    pricesPerKg: GradePrices
    capacityKg: float = Field(gt=0)
    remainingKg: float = Field(ge=0)
    validFrom: datetime
    validUntil: datetime
    # Offer terms the optimizer must respect (None = not stated by the buyer).
    minKg: int | None = Field(default=None, ge=0)
    deliveryWindowStart: datetime | None = None
    deliveryWindowEnd: datetime | None = None
    paymentTermsDays: int | None = Field(default=None, ge=0, le=90)
    # Offers are never deleted (plans, disputes and audits reference them): they move to "expired".
    status: Literal["open", "paused", "closed", "expired"] = "open"
    # Negotiation: the farmer (or FPO staff for the farmer) can ask for a better price once; the buyer accepts
    # (the offer's prices become the counter prices and DARE re-plans) or declines. History is in the audit log.
    counter: dict[str, Any] | None = None  # pricesPerKg, note, caseId, byRole, at, status: open|accepted|declined
    # Multi-lot cart: an offer made for one specific lot. The planner uses it for that lot only, so capacity a
    # buyer split across several lots is never double-counted. None = a normal offer for any lot of the crop.
    targetCaseId: PydanticObjectId | None = None
    cartId: PydanticObjectId | None = None

    class Settings(TimestampedDocument.Settings):
        name = "buyer_offers"
        indexes = [
            IndexModel([("buyerId", ASCENDING), ("status", ASCENDING)], name="buyer_status"),
            IndexModel([("crop", ASCENDING), ("status", ASCENDING)], name="crop_status"),
            IndexModel([("status", ASCENDING), ("validUntil", ASCENDING)], name="status_validUntil"),
        ]


# ── 5. fpos ───────────────────────────────────────────────────────────────
class CostSettings(BaseModel):
    """Per-FPO engine parameters (dashboard → Settings). Snapshotted into every plan."""

    handlingPerKg: float = Field(default=0.5, ge=0)
    transportBase: float = Field(default=0.4, ge=0)
    transportPerKm: float = Field(default=0.012, ge=0)
    avgSpeedKmh: float = Field(default=35, gt=0)
    roadFactor: float = Field(default=1.3, ge=1)
    vehicleCapacityKg: float = Field(default=1000, gt=0)
    truckFixedCost: float = Field(default=0, ge=0)
    baselineMarket: str = "Madanapalle"
    baselineDeductionPerKg: float = Field(default=1.0, ge=0, description="Mandi commission + unloading")
    # Staff-assisted mode: farmer membership approval + FPO triage before any plan. On by default; the demo
    # FPO created by scripts/seed.py turns it off so the self-serve demo flow keeps working.
    requireTriage: bool = True
    # Platform commission in basis points of the farmer's uplift over the mandi (never on gross). 0 until the
    # payment and legal structure is decided (see docs/pilot-review.md, "Needs professional verification").
    commissionBpOnUplift: int = Field(default=0, ge=0, le=2000)
    defaultPaymentTermsDays: int = Field(default=2, ge=0, le=90)
    # Planner inputs (CP-SAT): refuse mandi baselines older than this, time to load, time to reach the
    # local mandi, expected transit loss, haircut for buyers without a track record, exclusion rule.
    maxBaselineAgeHours: float = Field(default=48, gt=0, le=24 * 14)
    loadHours: float = Field(default=1.0, ge=0, le=24)
    mandiTravelHours: float = Field(default=2.0, ge=0, le=48)
    transitLossBpPerHour: int = Field(default=0, ge=0, le=1000)
    newBuyerReliabilityBp: int = Field(default=9000, ge=1000, le=10000)
    maxBuyerCancels30d: int = Field(default=2, ge=1, le=20)
    # Workflow: buyers confirm each allocation within this time or it lapses; automatic re-plans before the
    # FPO must step in; delivery dispute window; weight tolerance before a shortfall opens a dispute.
    buyerConfirmMinutes: int = Field(default=30, ge=5, le=24 * 60)
    maxAutoReplanRounds: int = Field(default=3, ge=0, le=10)
    disputeWindowHours: int = Field(default=24, ge=1, le=24 * 7)
    weightToleranceBp: int = Field(default=200, ge=0, le=2000)
    requireQuotedTransport: bool = False  # pilot: True once 2-3 transporters per route have quoted


class Fpo(TimestampedDocument):
    name: str
    registrationNo: str | None = None
    district: str
    state: str = "Andhra Pradesh"
    location: GeoPoint
    adminUserIds: list[PydanticObjectId] = Field(default_factory=list)
    memberCount: int = Field(default=0, ge=0)
    settings: CostSettings = Field(default_factory=CostSettings)

    class Settings(TimestampedDocument.Settings):
        name = "fpos"
        indexes = [IndexModel([("location", GEOSPHERE)], name="location_2dsphere")]


# ── 6. rescue_cases ───────────────────────────────────────────────────────
PhotoKind = Literal["full_lot", "close_up", "damage", "packaging", "scale", "other"]
Packaging = Literal["crates", "bags", "loose", "other"]
VerificationStatus = Literal["pending", "approved", "correction_requested", "rejected"]


class CasePhoto(BaseModel):
    key: str
    kind: PhotoKind = "other"


class Verification(BaseModel):
    """FPO decision on a listing. AI grades are suggestions; only this records an FPO check."""
    status: VerificationStatus = "pending"
    reason: str | None = Field(default=None, max_length=300)
    fields: list[str] = Field(default_factory=list, max_length=20)  # what the farmer must correct
    by: PydanticObjectId | None = None
    at: datetime | None = None


class AiGrade(BaseModel):
    A: float = Field(ge=0, le=100)
    B: float = Field(ge=0, le=100)
    C: float = Field(ge=0, le=100)
    model: str
    confidence: float = Field(ge=0, le=1)
    correctedByFarmer: bool = False
    notes: str | None = Field(default=None, max_length=200)
    suggested: dict[str, float] | None = None  # the model's own split, kept when the farmer corrects it


class RescueCase(TimestampedDocument):
    caseNo: str = Field(pattern=r"^HR-\d{4,}$")
    farmerId: PydanticObjectId
    fpoId: PydanticObjectId | None = None
    crop: str
    qtyKg: float = Field(gt=0)
    reason: CaseReason
    voiceNoteUrl: str | None = None
    transcript: str | None = None
    transcriptSource: dict[str, Any] | None = None  # provider, model, suggested text, editedByFarmer
    photos: list[str] = Field(default_factory=list, max_length=8)  # storage keys, served as signed URLs
    aiGrade: AiGrade | None = None
    ripeness: Literal["green", "turning", "ripe", "overripe"] | None = None
    spoilageDeadline: datetime | None = None
    location: GeoPoint
    baselinePricePerKg: float | None = Field(default=None, ge=0)
    baselineSource: dict[str, Any] | None = None  # which mandi price record the baseline came from
    status: CaseStatus = "draft"
    activePlanId: PydanticObjectId | None = None
    # Client-generated draft id (offline queue): a retried report never creates a second case.
    clientDraftId: str | None = Field(default=None, min_length=8, max_length=64)
    # FPO triage: staff confirm quantity, grade and deadline before planning (staff-assisted mode).
    triagedAt: datetime | None = None
    triagedBy: PydanticObjectId | None = None
    # Weighed at pickup by FPO staff; once set it replaces qtyKg as the quantity the optimizer may use.
    qtyWeighedKg: int | None = Field(default=None, ge=0)
    expiredAt: datetime | None = None
    autoReplanRounds: int = Field(default=0, ge=0)
    needsFpoAttention: str | None = Field(default=None, max_length=200)
    # Listing details (all optional; never invented by voice extraction)
    variety: str | None = Field(default=None, max_length=60)
    harvestDate: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")  # YYYY-MM-DD
    readyFrom: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")    # ready for pickup from
    packaging: Packaging | None = None
    expectedPricePerKg: float | None = Field(default=None, ge=0, le=1000)
    minPricePerKg: float | None = Field(default=None, ge=0, le=1000)  # private: farmer + own FPO only; planner floor
    notes: str | None = Field(default=None, max_length=500)
    photoMeta: list[CasePhoto] = Field(default_factory=list, max_length=8)
    extraction: dict[str, Any] | None = None  # which fields came from the farmer's voice, with the words they came from
    confirmedAt: datetime | None = None       # farmer reviewed and confirmed before sending
    verification: Verification | None = None

    class Settings(TimestampedDocument.Settings):
        name = "rescue_cases"
        indexes = [
            IndexModel([("caseNo", ASCENDING)], unique=True, name="caseNo_unique"),
            IndexModel([("farmerId", ASCENDING), ("clientDraftId", ASCENDING)], unique=True, name="farmer_draft_unique",
                       partialFilterExpression={"clientDraftId": {"$type": "string"}}),
            IndexModel([("farmerId", ASCENDING), ("createdAt", DESCENDING)], name="farmer_created"),
            IndexModel([("fpoId", ASCENDING), ("status", ASCENDING)], name="fpo_status"),
            IndexModel([("location", GEOSPHERE)], name="location_2dsphere"),
            IndexModel([("status", ASCENDING), ("spoilageDeadline", ASCENDING)], name="status_deadline"),
        ]


# ── 7. rescue_plans (versioned, never overwritten) ────────────────────────
class PlanItem(BaseModel):
    grade: Grade
    kg: float
    price: float
    gross: float
    transport: float
    handling: float
    grossPaise: int | None = None
    transportPaise: int | None = None
    handlingPaise: int | None = None


class PlanLine(BaseModel):
    buyerId: PydanticObjectId
    offerId: PydanticObjectId | None = None
    buyerName: str
    buyerType: BuyerType
    km: float
    travelH: float
    items: list[PlanItem]
    kg: float
    gross: float
    costs: float
    net: float
    trucks: int | None = None
    truckCost: float | None = None
    netPaise: int | None = None
    transportBasis: Literal["estimate", "quoted"] | None = None
    vehicles: list[str] = Field(default_factory=list)
    reliabilityBp: int | None = None


class RejectedBuyer(BaseModel):
    buyerId: PydanticObjectId
    buyerName: str
    reason: str


class RescuePlan(TimestampedDocument):
    caseId: PydanticObjectId
    version: int = Field(ge=1)
    trigger: Literal["initial", "buyer_cancelled", "new_offer", "manual", "allocation_lapsed", "quantity_changed"]
    solver: Literal["greedy", "ortools", "cpsat"]
    inputsSnapshot: dict[str, Any]  # lot, every offer used, distances, cost settings, baseline — traceability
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
    # CP-SAT plans: mandi fallback, exact paise totals, independent validation and solver statistics.
    mandiKg: float = 0
    mandiValue: float = 0
    netPaise: int | None = None
    expectedNetPaise: int | None = None
    baselinePaise: int | None = None
    transportBasis: Literal["estimate", "quoted", "mixed"] | None = None
    validation: dict[str, Any] | None = None
    solverStats: dict[str, Any] | None = None
    status: Literal["proposed", "accepted", "superseded"] = "proposed"
    acceptedAt: datetime | None = None

    class Settings(TimestampedDocument.Settings):
        name = "rescue_plans"
        indexes = [
            IndexModel([("caseId", ASCENDING), ("version", ASCENDING)], unique=True, name="case_version_unique"),
            IndexModel([("status", ASCENDING)], name="status"),
        ]


# ── 8. shipments ──────────────────────────────────────────────────────────
class DeliveryProof(BaseModel):
    photos: list[str] = Field(default_factory=list)
    receivedKg: float | None = Field(default=None, ge=0)
    gradeOk: bool | None = None
    note: str | None = None


class TrackPoint(BaseModel):
    at: datetime
    location: GeoPoint


class Shipment(TimestampedDocument):
    planId: PydanticObjectId
    caseId: PydanticObjectId
    buyerId: PydanticObjectId
    offerId: PydanticObjectId | None = None
    transporterId: PydanticObjectId | None = None
    vehicleNo: str | None = None
    driverPhone: E164 | None = None
    kg: float = Field(gt=0)
    items: list[PlanItem] = Field(default_factory=list)
    pickupAt: datetime | None = None
    eta: datetime | None = None
    status: Literal["assigned", "picked_up", "delivered", "rejected_at_delivery", "cancelled", "lapsed",
                    "disputed"] = "assigned"
    confirmBy: datetime | None = None          # buyer must confirm before this or the allocation lapses
    buyerConfirmedAt: datetime | None = None
    buyerConfirmedVia: Literal["app", "fpo_phone"] | None = None
    quoteId: PydanticObjectId | None = None
    bookedAt: datetime | None = None
    bookedBy: PydanticObjectId | None = None
    pickupWeighed: dict[str, int] | None = None  # kg per grade weighed at pickup by FPO staff
    pickupWeighedBy: PydanticObjectId | None = None
    pickupPhotos: list[str] = Field(default_factory=list)
    handover: dict[str, Any] | None = None       # buyer receipt + farmer/FPO acknowledgement (two-party)
    # Booked trip cost from a transport quote (integer paise). When set it replaces the per-kg estimate.
    transportCostPaise: int | None = Field(default=None, ge=0)
    buyerConfirmed: bool = False
    cancelReason: str | None = None
    deliveryProof: DeliveryProof | None = None
    tracking: list[TrackPoint] = Field(default_factory=list)
    # Transporter portal: the transporter accepts the booked trip and posts trip updates with photos.
    transporterAcceptedAt: datetime | None = None
    tripEvents: list[dict[str, Any]] = Field(default_factory=list, max_length=20)

    class Settings(TimestampedDocument.Settings):
        name = "shipments"
        indexes = [
            IndexModel([("caseId", ASCENDING)], name="case"),
            IndexModel([("buyerId", ASCENDING), ("status", ASCENDING)], name="buyer_status"),
            IndexModel([("status", ASCENDING)], name="status"),
        ]


# ── 9. payments (amount due per shipment; money of record lives in ledger_journals) ──
class Payment(TimestampedDocument):
    """What a buyer owes a farmer for one delivered load. DARE never holds or moves the money: the buyer
    pays the farmer directly (UPI / bank), the buyer can only *claim* it paid, and the payment counts as
    paid only when the farmer (or FPO staff on the farmer's behalf, with evidence) confirms receipt."""

    shipmentId: PydanticObjectId
    farmerId: PydanticObjectId
    buyerId: PydanticObjectId
    fpoId: PydanticObjectId | None = None
    caseId: PydanticObjectId | None = None
    amount: float = Field(ge=0)  # rupees, display only (= amountPaise / 100)
    amountPaise: int = Field(default=0, ge=0)  # owed by the buyer for accepted produce (ledger: buyer_receivable)
    receivedPaise: int = Field(default=0, ge=0)  # confirmed received by the farmer (ledger: payment_received)
    status: Literal["pending", "claimed", "paid", "disputed"] = "pending"
    method: Literal["upi", "bank_transfer", "cash", "other", "cashfree"] | None = None
    reference: str | None = None
    dueAt: datetime | None = None
    claimedAt: datetime | None = None
    paidAt: datetime | None = None  # when receipt was confirmed
    confirmedBy: PydanticObjectId | None = None
    confirmedByRole: Literal["farmer", "fpo_admin", "super_admin", "gateway"] | None = None
    gatewayOrderId: str | None = None  # the Cashfree order that paid it (when paid through the platform)
    gatewayPaymentId: str | None = None
    confirmEvidence: str | None = Field(default=None, max_length=500)
    settlementJournalId: PydanticObjectId | None = None
    receiptJournalId: PydanticObjectId | None = None

    class Settings(TimestampedDocument.Settings):
        name = "payments"
        indexes = [
            IndexModel([("shipmentId", ASCENDING)], unique=True, name="shipment_unique"),
            IndexModel([("farmerId", ASCENDING), ("status", ASCENDING)], name="farmer_status"),
            IndexModel([("buyerId", ASCENDING), ("status", ASCENDING)], name="buyer_status"),
            IndexModel([("fpoId", ASCENDING), ("status", ASCENDING), ("dueAt", ASCENDING)], name="fpo_status_due"),
            # One bank/UPI reference can settle one payment only (duplicate payment records).
            IndexModel([("buyerId", ASCENDING), ("method", ASCENDING), ("reference", ASCENDING)], unique=True,
                       name="buyer_reference_unique", partialFilterExpression={"reference": {"$type": "string"}}),
        ]


class GatewayOrder(TimestampedDocument):
    """One checkout attempt through the payment gateway (Cashfree) for one Payment. The buyer pays the
    platform; the gateway's webhook (signature checked) or a status re-check marks the Payment paid."""

    orderId: str = Field(max_length=45)  # our id, sent to Cashfree as order_id
    paymentId: PydanticObjectId
    buyerId: PydanticObjectId
    fpoId: PydanticObjectId | None = None
    provider: Literal["cashfree"] = "cashfree"
    env: Literal["test", "production"] = "test"
    amountPaise: int = Field(ge=100)
    status: Literal["created", "paid", "failed", "expired"] = "created"
    cfOrderId: str | None = None
    cfPaymentId: str | None = None
    paymentSessionId: str | None = Field(default=None, max_length=500)
    paymentMethod: str | None = Field(default=None, max_length=40)
    paidAt: datetime | None = None
    lastEvent: str | None = Field(default=None, max_length=60)

    class Settings(TimestampedDocument.Settings):
        name = "gateway_orders"
        indexes = [
            IndexModel([("orderId", ASCENDING)], unique=True, name="order_unique"),
            IndexModel([("paymentId", ASCENDING), ("status", ASCENDING)], name="payment_status"),
        ]


# ── ledger_journals (append-only double-entry, integer paise) ─────────────
LedgerAccount = Literal["buyer_receivable", "farmer_payable", "transporter_payable", "platform_commission"]


class LedgerLine(BaseModel):
    account: LedgerAccount
    party: str = Field(max_length=80)  # "buyer:<id>", "farmer:<id>", "transporter:<id|unassigned>", "platform"
    debitPaise: int = Field(default=0, ge=0)
    creditPaise: int = Field(default=0, ge=0)
    memo: str | None = Field(default=None, max_length=200)


class LedgerJournal(Document):
    """One balanced journal per business event, stored as a single document so it is written atomically
    (all lines or none). Never updated or deleted: corrections are reversal journals. `sourceKey` is unique,
    so the same event can never be posted twice."""

    sourceKey: str = Field(max_length=160)
    kind: Literal["sale_settlement", "payment_received", "transport_paid", "reversal"]
    fpoId: PydanticObjectId | None = None
    caseId: PydanticObjectId | None = None
    shipmentId: PydanticObjectId | None = None
    paymentId: PydanticObjectId | None = None
    reversalOf: PydanticObjectId | None = None
    lines: list[LedgerLine] = Field(min_length=2)
    totalPaise: int = Field(gt=0)
    narrative: str = Field(max_length=300)
    postedBy: PydanticObjectId | None = None
    postedByRole: str | None = None
    postedAt: datetime = Field(default_factory=utcnow)
    isDemo: bool = False

    class Settings:
        name = "ledger_journals"
        indexes = [
            IndexModel([("sourceKey", ASCENDING)], unique=True, name="sourceKey_unique"),
            IndexModel([("reversalOf", ASCENDING)], unique=True, name="reversal_unique",
                       partialFilterExpression={"reversalOf": {"$type": "objectId"}}),
            IndexModel([("fpoId", ASCENDING), ("postedAt", DESCENDING)], name="fpo_posted"),
            IndexModel([("caseId", ASCENDING)], name="case"),
            IndexModel([("lines.party", ASCENDING)], name="party"),
        ]


# ── disputes (delivery: weight, grade, non-delivery) ─────────────────────
class Dispute(TimestampedDocument):
    shipmentId: PydanticObjectId
    caseId: PydanticObjectId
    fpoId: PydanticObjectId | None = None
    raisedBy: PydanticObjectId | None = None
    raisedByRole: str
    reason: Literal["short_weight", "grade", "not_delivered", "damaged", "other"]
    note: str | None = Field(default=None, max_length=500)
    buyerReceivedKg: dict[str, int] | None = None
    pickupWeighedKg: dict[str, int] | None = None
    evidence: list[str] = Field(default_factory=list, max_length=10)
    status: Literal["open", "decided", "withdrawn"] = "open"
    deadline: datetime
    decision: dict[str, Any] | None = None  # acceptedKg per grade, note, decidedBy, decidedAt

    class Settings(TimestampedDocument.Settings):
        name = "disputes"
        indexes = [
            IndexModel([("shipmentId", ASCENDING)], unique=True, name="one_open_per_shipment",
                       partialFilterExpression={"status": "open"}),
            IndexModel([("fpoId", ASCENDING), ("status", ASCENDING), ("deadline", ASCENDING)], name="fpo_status_deadline"),
        ]


# ── transport_quotes (real per-trip prices from transporters) ─────────────
class TransportQuote(TimestampedDocument):
    fpoId: PydanticObjectId
    transporterId: PydanticObjectId | None = None
    transporterName: str = Field(max_length=120)
    vehicleType: str = Field(max_length=40)
    capacityKg: int = Field(gt=0)
    tripCostPaise: int = Field(gt=0)
    stops: list[PydanticObjectId] = Field(min_length=1, max_length=6)  # buyer ids, in route order
    hoursToStop: list[float] = Field(min_length=1, max_length=6)
    kmToStop: list[float] = Field(default_factory=list, max_length=6)
    maxTrips: int = Field(default=1, ge=1, le=10)
    validFrom: datetime
    validUntil: datetime
    source: Literal["phone", "written", "rate_card", "app"]
    enteredBy: PydanticObjectId | None = None
    status: Literal["open", "withdrawn", "expired"] = "open"

    class Settings(TimestampedDocument.Settings):
        name = "transport_quotes"
        indexes = [IndexModel([("fpoId", ASCENDING), ("status", ASCENDING), ("validUntil", ASCENDING)],
                              name="fpo_status_valid")]


# ── outbox_events (durable background work, written in the same transaction) ──
class OutboxEvent(Document):
    type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    dedupeKey: str
    status: Literal["pending", "processing", "done", "failed"] = "pending"
    attempts: int = 0
    nextAttemptAt: datetime = Field(default_factory=utcnow)
    lastError: str | None = None
    createdAt: datetime = Field(default_factory=utcnow)
    processedAt: datetime | None = None
    lockedUntil: datetime | None = None

    class Settings:
        name = "outbox_events"
        indexes = [
            IndexModel([("dedupeKey", ASCENDING)], unique=True, name="dedupe_unique"),
            IndexModel([("status", ASCENDING), ("nextAttemptAt", ASCENDING)], name="status_next"),
        ]


# ── 10. transporters ──────────────────────────────────────────────────────
class Vehicle(BaseModel):
    vehicleNo: str = Field(pattern=r"^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{1,4}$")
    vehicleType: str = Field(max_length=40)
    capacityKg: int = Field(gt=0, le=40000)


class Transporter(TimestampedDocument):
    name: str
    phone: E164
    vehicleType: str
    capacityKg: float = Field(gt=0)
    ratePerKm: float = Field(ge=0)
    baseLocation: GeoPoint
    available: bool = True
    fpoId: PydanticObjectId | None = None
    # Self-registered transporters (transporter portal) have a user account and need the FPO's verification
    # before they can quote or take trips. Records the FPO entered itself stay "verified".
    userId: PydanticObjectId | None = None
    status: Literal["pending", "verified", "suspended"] = "verified"
    statusBy: PydanticObjectId | None = None
    statusAt: datetime | None = None
    vehicles: list[Vehicle] = Field(default_factory=list, max_length=20)

    class Settings(TimestampedDocument.Settings):
        name = "transporters"
        indexes = [IndexModel([("baseLocation", GEOSPHERE)], name="baseLocation_2dsphere"),
                   IndexModel([("userId", ASCENDING)], unique=True, name="user_unique",
                              partialFilterExpression={"userId": {"$type": "objectId"}})]


# ── 11. mandi_prices (time-series) ────────────────────────────────────────
class MandiMeta(BaseModel):
    market: str
    district: str
    state: str
    commodity: str
    variety: str | None = None


class MandiPrice(Document):
    """Time-series collection: no updatedAt (records are immutable), createdAt via ingestedAt."""

    date: datetime
    meta: MandiMeta
    minPrice: float = Field(ge=0)
    maxPrice: float = Field(ge=0)
    modalPrice: float = Field(ge=0)
    unit: Literal["Rs/Quintal"] = "Rs/Quintal"
    source: Literal["agmarknet", "demo"] = "agmarknet"
    ingestedAt: datetime = Field(default_factory=utcnow)
    isDemo: bool = False

    class Settings:
        name = "mandi_prices"
        timeseries = TimeSeriesConfig(time_field="date", meta_field="meta", granularity=Granularity.hours)
        indexes = [
            IndexModel([("meta.commodity", ASCENDING), ("meta.market", ASCENDING), ("date", DESCENDING)],
                       name="commodity_market_date"),
        ]


class PriceAlert(TimestampedDocument):
    """"Tell me when Tomato reaches ₹X/kg" (at one mandi, or any mandi). Checked after prices arrive; a
    notification goes out once per new price date that meets the target."""

    userId: PydanticObjectId
    commodity: str = Field(min_length=2, max_length=40)
    market: str | None = Field(default=None, max_length=80)  # None = any mandi
    targetPerKg: float = Field(gt=0, le=10000)
    active: bool = True
    lastNotifiedPriceDate: datetime | None = None
    lastNotifiedAt: datetime | None = None
    lastNotifiedPerKg: float | None = None

    class Settings(TimestampedDocument.Settings):
        name = "price_alerts"
        indexes = [IndexModel([("userId", ASCENDING), ("active", ASCENDING)], name="user_active"),
                   IndexModel([("active", ASCENDING), ("commodity", ASCENDING)], name="active_commodity")]


# ── 12. notifications ─────────────────────────────────────────────────────
class Notification(TimestampedDocument):
    userId: PydanticObjectId
    type: str
    title: str
    body: str
    data: dict[str, Any] = Field(default_factory=dict)
    channel: Literal["push", "sms", "whatsapp", "in_app"] = "push"
    readAt: datetime | None = None
    sentAt: datetime | None = None

    class Settings(TimestampedDocument.Settings):
        name = "notifications"
        indexes = [
            IndexModel([("userId", ASCENDING), ("createdAt", DESCENDING)], name="user_created"),
            IndexModel([("createdAt", ASCENDING)], expireAfterSeconds=90 * 24 * 3600, name="ttl_90d"),
        ]


# ── 13. audit_logs (append-only) ──────────────────────────────────────────
class AuditLog(Document):
    actorId: PydanticObjectId | None = None
    action: str
    entity: str
    entityId: str
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    ip: str | None = None
    at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "audit_logs"
        indexes = [
            IndexModel([("entity", ASCENDING), ("entityId", ASCENDING), ("at", DESCENDING)], name="entity_at"),
            IndexModel([("actorId", ASCENDING), ("at", DESCENDING)], name="actor_at"),
        ]


# ── 14. otp_sessions ──────────────────────────────────────────────────────
class OtpSession(TimestampedDocument):
    phone: E164
    codeHash: str
    attempts: int = Field(default=0, ge=0)
    expiresAt: datetime

    class Settings(TimestampedDocument.Settings):
        name = "otp_sessions"
        indexes = [
            IndexModel([("phone", ASCENDING)], name="phone"),
            IndexModel([("expiresAt", ASCENDING)], expireAfterSeconds=0, name="ttl_expiresAt"),
        ]


# ── auth_sessions (refresh-token rotation) ────────────────────────────────
class AuthSession(TimestampedDocument):
    """One row per refresh token. Rotation: each refresh revokes the old row and creates a new one in
    the same family. Re-using a revoked token revokes the whole family (token theft detection)."""

    userId: PydanticObjectId
    familyId: str
    tokenHash: str
    client: Literal["web", "mobile"]
    expiresAt: datetime
    revokedAt: datetime | None = None
    replacedBy: PydanticObjectId | None = None
    ip: str | None = None
    userAgent: str | None = Field(default=None, max_length=300)

    class Settings(TimestampedDocument.Settings):
        name = "auth_sessions"
        indexes = [
            IndexModel([("tokenHash", ASCENDING)], unique=True, name="token_unique"),
            IndexModel([("familyId", ASCENDING)], name="family"),
            IndexModel([("expiresAt", ASCENDING)], expireAfterSeconds=0, name="ttl_expiresAt"),
        ]


# ── rate_limits (fixed windows, auto-expire) ──────────────────────────────
class RateLimit(Document):
    id: str  # type: ignore[assignment]  # "<bucket>:<key>:<window>"
    hits: int = 0
    expiresAt: datetime

    class Settings:
        name = "rate_limits"
        indexes = [IndexModel([("expiresAt", ASCENDING)], expireAfterSeconds=0, name="ttl_expiresAt")]


# ── realtime_events (cross-instance WebSocket relay via change streams) ───
class RealtimeEvent(Document):
    origin: str  # API instance id that published it
    rooms: list[str]
    event: str
    data: dict[str, Any]
    at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "realtime_events"
        indexes = [IndexModel([("at", ASCENDING)], expireAfterSeconds=24 * 3600, name="ttl_1d")]


# ── org_buyer_links (per-FPO buyer verification: tenant isolation) ────────
class OrgBuyerLink(TimestampedDocument):
    """A buyer is a global business, but whether it is trusted is decided by each FPO separately. Plans for
    an FPO's lots only use buyers this FPO verified; one FPO can never verify or suspend another FPO's buyers."""

    fpoId: PydanticObjectId
    buyerId: PydanticObjectId
    status: Literal["pending", "verified", "suspended"] = "pending"
    decidedBy: PydanticObjectId | None = None
    decidedAt: datetime | None = None
    evidence: str | None = Field(default=None, max_length=500)  # field visit, GSTIN/FSSAI check, trial order
    creditTermsDays: int | None = Field(default=None, ge=0, le=90)
    # Reliability the planner applies to this buyer's prices (10000 = proven). None → the FPO default for
    # new buyers. Set from the track record (loads completed, short-weighing, payment days).
    reliabilityBp: int | None = Field(default=None, ge=1000, le=10000)

    class Settings(TimestampedDocument.Settings):
        name = "org_buyer_links"
        indexes = [
            IndexModel([("fpoId", ASCENDING), ("buyerId", ASCENDING)], unique=True, name="fpo_buyer_unique"),
            IndexModel([("buyerId", ASCENDING)], name="buyer"),
        ]


# ── idempotency_keys (exactly-once effects for retried writes) ────────────
class IdempotencyRecord(Document):
    id: str  # type: ignore[assignment]  # sha256(user id + Idempotency-Key)
    userId: str
    method: str
    path: str
    requestHash: str
    state: Literal["in_progress", "completed"] = "in_progress"
    statusCode: int | None = None
    body: str | None = None
    contentType: str | None = None
    createdAt: datetime = Field(default_factory=utcnow)
    expiresAt: datetime

    class Settings:
        name = "idempotency_keys"
        indexes = [IndexModel([("expiresAt", ASCENDING)], expireAfterSeconds=0, name="ttl_expiresAt")]


# ── counters (atomic case numbers HR-xxxx) ────────────────────────────────
class Counter(Document):
    id: str  # type: ignore[assignment]
    seq: int = 0

    class Settings:
        name = "counters"


# ── WhatsApp channel (docs/whatsapp.md) ───────────────────────────────────
class WaContact(TimestampedDocument):
    """One WhatsApp number talking to Panta Mitra. Linking it to a user needs proof of the phone (an SMS code or
    a code from the signed-in app); choosing a role in the chat never grants one. `flow`/`step`/`data` hold the
    conversation in progress (a draft listing, an action waiting for confirmation)."""

    waId: str = Field(pattern=r"^[1-9]\d{6,14}$")  # sender number as WhatsApp sends it (digits, no +)
    phone: E164
    userId: PydanticObjectId | None = None
    linkedAt: datetime | None = None
    linkMethod: Literal["sms_otp", "app_code", "whatsapp_number"] | None = None
    language: Literal["en", "te"] | None = None
    profileName: str | None = Field(default=None, max_length=80)
    optedOut: bool = False  # STOP: no business-initiated messages until START
    optedOutAt: datetime | None = None
    lastInboundAt: datetime | None = None  # the 24-hour customer-service window starts here
    flow: str | None = Field(default=None, max_length=40)
    step: str | None = Field(default=None, max_length=40)
    data: dict[str, Any] = Field(default_factory=dict)
    stepUpUntil: datetime | None = None  # FPO high-risk actions allowed until (fresh SMS code)

    class Settings(TimestampedDocument.Settings):
        name = "wa_contacts"
        indexes = [IndexModel([("waId", ASCENDING)], unique=True, name="waId_unique"),
                   IndexModel([("userId", ASCENDING)], name="user")]


class WaMessage(Document):
    """Message log for delivery status, idempotency (one row per inbound wamid) and support. Bodies are kept
    as a short summary only, never codes, prices the user typed as private, or media."""

    direction: Literal["in", "out"]
    wamid: str | None = Field(default=None, max_length=200)
    waId: str
    userId: PydanticObjectId | None = None
    type: str = Field(max_length=40)
    summary: str | None = Field(default=None, max_length=200)
    # inbound only, until processed: the raw webhook message, so a message caught by a restart is not lost
    payload: dict[str, Any] | None = None
    status: Literal["received", "processing", "processed", "failed", "sent", "delivered", "read", "skipped"] = "received"
    error: str | None = Field(default=None, max_length=300)
    at: datetime = Field(default_factory=utcnow)
    statusAt: datetime | None = None

    class Settings:
        name = "wa_messages"
        indexes = [
            IndexModel([("wamid", ASCENDING)], unique=True, name="wamid_unique",
                       partialFilterExpression={"wamid": {"$type": "string"}}),
            IndexModel([("waId", ASCENDING), ("at", DESCENDING)], name="wa_at"),
            IndexModel([("status", ASCENDING), ("at", ASCENDING)], name="status_at"),
            IndexModel([("at", ASCENDING)], expireAfterSeconds=90 * 24 * 3600, name="ttl_90d"),
        ]


class WaCode(Document):
    """One-time codes for the WhatsApp channel: linking a number (sent by SMS, or shown in the signed-in app) and
    step-up before FPO high-risk actions. Stored hashed; expire on their own."""

    phone: E164
    purpose: Literal["link_sms", "link_app", "step_up"]
    codeHash: str
    attempts: int = Field(default=0, ge=0)
    expiresAt: datetime

    class Settings:
        name = "wa_codes"
        indexes = [IndexModel([("phone", ASCENDING), ("purpose", ASCENDING)], unique=True, name="phone_purpose"),
                   IndexModel([("expiresAt", ASCENDING)], expireAfterSeconds=0, name="ttl_expiresAt")]


# ── farm_expenses (farmer's own cost records; not part of the ledger) ─────
ExpenseCategory = Literal["seed", "fertilizer", "pesticide", "labour", "irrigation", "machinery", "transport",
                          "packaging", "land_lease", "storage", "other"]


class FarmExpense(TimestampedDocument):
    """What a farmer spent growing and selling a crop. Entered by the farmer (or FPO staff for the farmer);
    never inferred. Kept separate from the ledger: the ledger records money between parties, this records
    the farmer's own costs. Deleting is soft so profit history stays explainable."""

    farmerId: PydanticObjectId
    crop: str = Field(min_length=2, max_length=40)
    category: ExpenseCategory
    amountPaise: int = Field(gt=0, le=10_000_000_00)  # up to ₹1 crore per entry
    spentOn: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    caseId: PydanticObjectId | None = None  # the lot this cost belongs to, when the farmer says so
    note: str | None = Field(default=None, max_length=200)
    clientId: str | None = Field(default=None, min_length=8, max_length=64)  # offline queue id: one record per id
    enteredBy: PydanticObjectId | None = None
    enteredByRole: Literal["farmer", "fpo_admin", "fpo_staff"] = "farmer"
    deletedAt: datetime | None = None

    class Settings(TimestampedDocument.Settings):
        name = "farm_expenses"
        indexes = [
            IndexModel([("farmerId", ASCENDING), ("spentOn", DESCENDING)], name="farmer_spent"),
            IndexModel([("farmerId", ASCENDING), ("clientId", ASCENDING)], unique=True, name="farmer_client_unique",
                       partialFilterExpression={"clientId": {"$type": "string"}}),
            IndexModel([("caseId", ASCENDING)], name="case"),
        ]


# ── harvest_plans (farmer's planned harvest windows; estimates by the farmer) ──
class HarvestPlan(TimestampedDocument):
    """A harvest the farmer expects. Quantities and dates are the farmer's own estimate, never a sale. The
    calendar compares it with other members' plans and with real open buyer offers to suggest a day."""

    farmerId: PydanticObjectId
    fpoId: PydanticObjectId | None = None
    crop: str = Field(min_length=2, max_length=40)
    variety: str | None = Field(default=None, max_length=60)
    areaAcres: float | None = Field(default=None, gt=0, le=1000)
    expectedQtyKg: int = Field(gt=0, le=500_000)
    windowStart: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    windowEnd: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: Literal["planned", "harvested", "cancelled"] = "planned"
    harvestedOn: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    caseId: PydanticObjectId | None = None  # SOS lot raised from this harvest, if any
    note: str | None = Field(default=None, max_length=200)
    clientId: str | None = Field(default=None, min_length=8, max_length=64)

    class Settings(TimestampedDocument.Settings):
        name = "harvest_plans"
        indexes = [
            IndexModel([("farmerId", ASCENDING), ("windowStart", ASCENDING)], name="farmer_window"),
            IndexModel([("fpoId", ASCENDING), ("crop", ASCENDING), ("status", ASCENDING), ("windowStart", ASCENDING)],
                       name="fpo_crop_window"),
            IndexModel([("farmerId", ASCENDING), ("clientId", ASCENDING)], unique=True, name="farmer_client_unique",
                       partialFilterExpression={"clientId": {"$type": "string"}}),
        ]


# ── buyer_carts (multi-lot buying: one open cart per buyer) ───────────────
class CartItem(BaseModel):
    caseId: PydanticObjectId
    pricesPerKg: GradePrices
    maxKg: int = Field(gt=0, le=500_000)
    addedAt: datetime = Field(default_factory=utcnow)


class BuyerCart(TimestampedDocument):
    """Lots a buyer wants to bid on together. Prices and kg are the buyer's own. Checkout turns each item into
    an offer targeted at that lot (DARE then decides, as for any offer); nothing is bought at checkout."""

    buyerId: PydanticObjectId
    items: list[CartItem] = Field(default_factory=list, max_length=20)
    totalCapacityKg: int | None = Field(default=None, gt=0, le=2_000_000)  # truck/storage limit across lots
    status: Literal["open", "checked_out"] = "open"
    checkedOutAt: datetime | None = None
    result: list[dict[str, Any]] = Field(default_factory=list)

    class Settings(TimestampedDocument.Settings):
        name = "buyer_carts"
        indexes = [IndexModel([("buyerId", ASCENDING)], unique=True, name="one_open_cart_per_buyer",
                              partialFilterExpression={"status": "open"})]


# ── anomaly_flags (fraud and anomaly signals for human review) ────────────
AnomalyRule = Literal["offer_price_outlier", "quantity_overstated", "buyer_short_receipts", "payment_claim_disputed",
                      "buyer_cancels_after_confirm", "listing_burst", "duplicate_listing", "ledger_mismatch"]


class AnomalyFlag(TimestampedDocument):
    """A signal that something may be wrong, with the numbers behind it. Flags are for FPO staff to review.
    They never change a plan, a buyer's or farmer's status, reliability, exclusion or money: any action is a
    separate, deliberate step through the existing tools."""

    fpoId: PydanticObjectId | None = None
    key: str = Field(max_length=200)  # rule:subject (one flag per rule and subject, updated on every scan)
    rule: AnomalyRule
    subjectType: Literal["buyer", "farmer", "offer", "case", "ledger"]
    subjectId: str = Field(max_length=80)
    subjectLabel: str | None = Field(default=None, max_length=160)
    score: int = Field(ge=0, le=100)
    severity: Literal["low", "medium", "high"]
    title: str = Field(max_length=200)
    explanation: str = Field(max_length=600)
    evidence: dict[str, Any] = Field(default_factory=dict)
    active: bool = True  # false once the latest scan no longer sees the pattern (kept for history)
    firstSeenAt: datetime = Field(default_factory=utcnow)
    lastSeenAt: datetime = Field(default_factory=utcnow)
    status: Literal["open", "reviewed_ok", "confirmed", "dismissed"] = "open"
    reviewedBy: PydanticObjectId | None = None
    reviewedAt: datetime | None = None
    reviewNote: str | None = Field(default=None, max_length=500)

    class Settings(TimestampedDocument.Settings):
        name = "anomaly_flags"
        indexes = [
            IndexModel([("fpoId", ASCENDING), ("key", ASCENDING)], unique=True, name="fpo_key_unique"),
            IndexModel([("fpoId", ASCENDING), ("status", ASCENDING), ("score", DESCENDING)], name="fpo_status_score"),
        ]


ALL_DOCUMENTS: list[type[Document]] = [
    User, Farmer, Buyer, BuyerOffer, Fpo, RescueCase, RescuePlan, Shipment, Payment, Transporter,
    MandiPrice, Notification, AuditLog, OtpSession, AuthSession, RateLimit, RealtimeEvent, Counter,
    OrgBuyerLink, IdempotencyRecord, LedgerJournal, Dispute, TransportQuote, OutboxEvent,
    WaContact, WaMessage, WaCode, FarmExpense, HarvestPlan, BuyerCart, AnomalyFlag, GatewayOrder, PriceAlert,
]
