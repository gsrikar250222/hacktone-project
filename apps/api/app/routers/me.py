"""Profile, role select and onboarding (farmer / buyer)."""
from __future__ import annotations

from typing import Literal

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field

from ..deps import client_ip, current_user
from ..models import Buyer, Farmer, Fpo, GeoPoint, User
from ..schemas import BuyerOut, FarmerOut
from ..security import mask_upi
from ..services.audit import audit
from .auth import UserOut

router = APIRouter(prefix="/api/v1", tags=["me"])


class LatLngIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class MeOut(BaseModel):
    user: UserOut
    farmer: FarmerOut | None = None
    buyer: BuyerOut | None = None
    onboardingComplete: bool


Phone = Field(default=None, pattern=r"^\+[1-9]\d{6,14}$", examples=["+919876543210"])


class MePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    phone: str | None = Phone
    language: Literal["en", "te"] | None = None
    deviceToken: str | None = Field(default=None, max_length=300)


class FarmerOnboarding(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    village: str = Field(min_length=1, max_length=80)
    mandal: str | None = Field(default=None, max_length=80)
    district: str = Field(min_length=1, max_length=80)
    state: str = "Andhra Pradesh"
    location: LatLngIn
    landAcres: float | None = Field(default=None, ge=0, le=10000)
    crops: list[str] = Field(default_factory=list, max_length=20)
    experienceYears: int | None = Field(default=None, ge=0, le=80)
    fpoId: PydanticObjectId | None = None
    phone: str | None = Phone  # required when the account has no number yet (Google sign-in)
    upiId: str | None = Field(default=None, max_length=120, pattern=r"^[A-Za-z0-9._-]+@[A-Za-z]+$")


class BuyerOnboarding(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    businessName: str = Field(min_length=2, max_length=160)
    type: Literal["retail", "hotel", "processor", "storage", "mandi", "exporter"]
    gstin: str | None = Field(default=None, pattern=r"^[0-9A-Z]{15}$")
    fssaiLicence: str | None = Field(default=None, pattern=r"^\d{14}$")
    location: LatLngIn
    city: str = Field(min_length=1, max_length=80)
    acceptedCrops: list[str] = Field(min_length=1, max_length=20)
    acceptedGrades: list[Literal["A", "B", "C"]] = Field(min_length=1)
    receiveHours: float = Field(default=2, ge=0, le=72)
    phone: str | None = Phone  # required when the account has no number yet (Google sign-in)


async def _me(user: User) -> MeOut:
    farmer = await Farmer.find_one(Farmer.userId == user.id)
    buyer = await Buyer.find_one(Buyer.userId == user.id)
    done = user.role in ("fpo_admin", "fpo_staff", "super_admin", "transporter") or bool(farmer or buyer)
    return MeOut(user=UserOut.of(user), farmer=FarmerOut.of(farmer, name=user.name, phone=user.phone) if farmer else None,
                 buyer=BuyerOut.of(buyer) if buyer else None, onboardingComplete=done)


async def _set_phone(user: User, phone: str | None, *, required: bool) -> None:
    """A contact number for SMS / WhatsApp alerts and payment receipts. Google accounts add it here; it is
    not a login, so it is stored unverified unless it was proven with an SMS code."""
    if phone is None or phone == user.phone:
        if required and not user.phone:
            raise HTTPException(422, "Add your mobile number")
        return
    other = await User.find_one(User.phone == phone)
    if other is not None and other.id != user.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "This mobile number is already used by another account")
    user.phone, user.phoneVerified = phone, False


@router.get("/me", response_model=MeOut)
async def get_me(user: User = Depends(current_user)):
    return await _me(user)


@router.patch("/me", response_model=MeOut)
async def patch_me(body: MePatch, request: Request, user: User = Depends(current_user)):
    before = user.model_dump(include={"name", "language", "phone"})
    await _set_phone(user, body.phone, required=False)
    if body.name is not None:
        user.name = body.name
    if body.language is not None:
        user.language = body.language
    if body.deviceToken and body.deviceToken not in user.deviceTokens:
        user.deviceTokens = [*user.deviceTokens[-4:], body.deviceToken]
    await user.save()
    await audit(user.id, "user.updated", "users", user.id, before, user.model_dump(include={"name", "language", "phone"}),
                client_ip(request))
    return await _me(user)


def _check_role_free(user: User, role: str) -> None:
    if user.role not in (None, role):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Account already registered as {user.role}")


@router.post("/me/onboarding/farmer", response_model=MeOut)
async def onboard_farmer(body: FarmerOnboarding, request: Request, user: User = Depends(current_user)):
    _check_role_free(user, "farmer")
    await _set_phone(user, body.phone, required=True)
    if body.fpoId and await Fpo.get(body.fpoId) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "FPO not found")
    farmer = await Farmer.find_one(Farmer.userId == user.id)
    data = dict(fpoId=body.fpoId, village=body.village, mandal=body.mandal, district=body.district, state=body.state,
                location=GeoPoint.of(body.location.lat, body.location.lng), landAcres=body.landAcres, crops=body.crops,
                upiId=mask_upi(body.upiId), experienceYears=body.experienceYears)
    before = farmer.model_dump(mode="json") if farmer else None
    # Joining (or switching to) an FPO is a request the FPO must approve.
    if body.fpoId is None:
        data["membershipStatus"] = "pending"
    elif farmer is None or farmer.fpoId != body.fpoId:
        data["membershipStatus"] = "pending"
    if farmer:
        for k, v in data.items():
            setattr(farmer, k, v)
        await farmer.save()
    else:
        farmer = await Farmer(userId=user.id, **data).insert()
    user.role, user.name, user.fpoId = "farmer", body.name, body.fpoId
    await user.save()
    await audit(user.id, "farmer.onboarded", "farmers", farmer.id, before, farmer, client_ip(request))
    return await _me(user)


@router.post("/me/onboarding/buyer", response_model=MeOut)
async def onboard_buyer(body: BuyerOnboarding, request: Request, user: User = Depends(current_user)):
    _check_role_free(user, "buyer")
    await _set_phone(user, body.phone, required=True)
    buyer = await Buyer.find_one(Buyer.userId == user.id)
    data = body.model_dump(exclude={"name", "location", "phone"})
    data["location"] = GeoPoint.of(body.location.lat, body.location.lng)
    before = buyer.model_dump(mode="json") if buyer else None
    if buyer:
        for k, v in data.items():
            setattr(buyer, k, v)
        buyer.verified = False  # business details changed → FPO must re-verify
        await buyer.save()
    else:
        buyer = await Buyer(userId=user.id, verified=False, **data).insert()
    user.role, user.name = "buyer", body.name
    await user.save()
    await audit(user.id, "buyer.onboarded", "buyers", buyer.id, before, buyer, client_ip(request))
    return await _me(user)


@router.get("/fpos", tags=["public"])
async def list_fpos():
    """FPO picker for farmer onboarding."""
    return [{"id": str(f.id), "name": f.name, "district": f.district} for f in await Fpo.find_all().to_list()]


class PhotoOut(BaseModel):
    key: str
    url: str


@router.post("/me/photo", response_model=PhotoOut, status_code=201)
async def upload_profile_photo(request: Request, file: UploadFile = File(...), user: User = Depends(current_user)):
    """The user's own profile photo (farmers send it during registration, also from WhatsApp). Replaces the old one."""
    from ..integrations.storage import get_storage, sign_key
    from .uploads import _key, _read
    data, ct = await _read(file, "image")
    key = _key(f"profiles/{user.id}", "photo", ct)
    await get_storage().put(key, data, ct)
    before = {"photoKey": user.photoKey}
    user.photoKey = key
    await user.save()
    await audit(user.id, "user.photo_updated", "users", user.id, before, {"photoKey": key}, client_ip(request))
    return PhotoOut(key=key, url=sign_key(key) or "")
