"""Google sign-in (web) and phone OTP login (mobile, when enabled) → JWT access token + rotating refresh token.

Web: refresh token in an httpOnly Secure cookie (path /api/v1/auth). Mobile (header `X-Client: mobile`):
refresh token in the response body, kept in the device's secure storage.
"""
from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

from ..config import get_settings
from ..deps import client_ip, current_user
from ..integrations import google_auth
from ..integrations.sms import get_sms
from ..models import AuthSession, OtpSession, User, utcnow
from ..security import access_token, hash_otp, hash_refresh, new_otp, new_refresh_token, otp_matches
from ..services.audit import audit
from ..services.ratelimit import hit

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
COOKIE = "hr_refresh"
Phone = Annotated[str, Field(pattern=r"^\+[1-9]\d{6,14}$", examples=["+919876543210"])]


class OtpRequest(BaseModel):
    phone: Phone
    language: Literal["en", "te"] = "te"


class OtpRequestOut(BaseModel):
    sent: bool
    expiresInSeconds: int
    devCode: str | None = None


class OtpVerify(BaseModel):
    phone: Phone
    code: str = Field(pattern=r"^\d{6}$")


class RefreshIn(BaseModel):
    refreshToken: str | None = None


class GoogleIn(BaseModel):
    credential: str = Field(min_length=20, max_length=4096, description="Google Identity Services ID token")


class AuthConfigOut(BaseModel):
    googleClientId: str | None
    phoneOtp: bool


class UserOut(BaseModel):
    id: str
    phone: str | None
    email: str | None = None
    name: str | None
    role: str | None
    language: str
    fpoId: str | None
    status: str

    @classmethod
    def of(cls, u: User) -> UserOut:
        return cls(id=str(u.id), phone=u.phone, email=u.email, name=u.name, role=u.role, language=u.language,
                   fpoId=str(u.fpoId) if u.fpoId else None, status=u.status)


class TokenOut(BaseModel):
    accessToken: str
    tokenType: Literal["bearer"] = "bearer"
    expiresIn: int
    refreshToken: str | None = None  # mobile only
    user: UserOut
    isNewUser: bool = False


OTP_TEXT = {
    "en": "{code} is your Panta Mitra login code. It expires in {m} minutes. Never share it.",
    "te": "{code} మీ పంట మిత్ర లాగిన్ కోడ్. {m} నిమిషాల్లో గడువు ముగుస్తుంది. ఎవరికీ చెప్పకండి.",
}


@router.get("/config", response_model=AuthConfigOut)
async def auth_config():
    """Which sign-in methods are on. The Google client ID is public (it is in every sign-in page)."""
    s = get_settings()
    return AuthConfigOut(googleClientId=s.google_client_id, phoneOtp=s.auth_phone_otp_enabled)


def _otp_on() -> None:
    if not get_settings().auth_phone_otp_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Phone sign-in is turned off. Sign in with Google.")


@router.post("/otp/request", response_model=OtpRequestOut)
async def otp_request(body: OtpRequest, request: Request):
    _otp_on()
    s = get_settings()
    ip = client_ip(request) or "unknown"
    if not await hit("otp_ip", ip, s.otp_requests_per_ip_per_hour, 3600) or \
            not await hit("otp_phone", body.phone, s.otp_requests_per_hour, 3600):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many codes requested. Try again later.")
    code = new_otp()
    await OtpSession.find(OtpSession.phone == body.phone).delete()
    await OtpSession(phone=body.phone, codeHash=hash_otp(body.phone, code),
                     expiresAt=utcnow() + timedelta(minutes=s.otp_ttl_minutes)).insert()
    await get_sms().send(body.phone, OTP_TEXT[body.language].format(code=code, m=s.otp_ttl_minutes), otp=code)
    echo = code if (s.otp_dev_echo and s.env != "production") else None
    return OtpRequestOut(sent=True, expiresInSeconds=s.otp_ttl_minutes * 60, devCode=echo)


async def _issue(user: User, response: Response, client: str, request: Request, family: str | None = None,
                 is_new: bool = False) -> TokenOut:
    s = get_settings()
    token, token_hash = new_refresh_token()
    sess = await AuthSession(userId=user.id, familyId=family or secrets.token_hex(12), tokenHash=token_hash,
                             client="mobile" if client == "mobile" else "web",
                             expiresAt=utcnow() + timedelta(days=s.refresh_token_days), ip=client_ip(request),
                             userAgent=(request.headers.get("user-agent") or "")[:300]).insert()
    access, ttl = access_token(user)
    out = TokenOut(accessToken=access, expiresIn=ttl, user=UserOut.of(user), isNewUser=is_new)
    if sess.client == "mobile":
        out.refreshToken = token
    else:
        response.set_cookie(COOKIE, token, max_age=s.refresh_token_days * 86400, httponly=True,
                            secure=s.cookie_secure, samesite="none" if s.cookie_secure else "lax",
                            path="/api/v1/auth")
    return out


@router.post("/otp/verify", response_model=TokenOut)
async def otp_verify(body: OtpVerify, request: Request, response: Response,
                     x_client: Annotated[str | None, Header()] = None):
    _otp_on()
    s = get_settings()
    otp = await OtpSession.find_one(OtpSession.phone == body.phone)
    if otp is None or otp.expiresAt < utcnow():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code expired. Request a new one.")
    if otp.attempts >= s.otp_max_attempts:
        await otp.delete()
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong attempts. Request a new code.")
    if not otp_matches(body.phone, body.code, otp.codeHash):
        await OtpSession.get_pymongo_collection().update_one({"_id": otp.id}, {"$inc": {"attempts": 1}})
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Wrong code")
    await otp.delete()

    user = await User.find_one(User.phone == body.phone)
    is_new = user is None
    if user is None:
        role = "super_admin" if body.phone in s.super_admin_phones else None
        user = await User(phone=body.phone, phoneVerified=True, role=role).insert()
        await audit(user.id, "user.created", "users", user.id, after={"phone": user.phone, "role": role},
                    ip=client_ip(request))
    if user.status != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account suspended. Contact your FPO.")
    user.lastLoginAt = utcnow()
    await user.save()
    await audit(user.id, "auth.login", "users", user.id, ip=client_ip(request))
    return await _issue(user, response, x_client or "web", request, is_new=is_new)


@router.post("/google", response_model=TokenOut)
async def google_sign_in(body: GoogleIn, request: Request, response: Response,
                         x_client: Annotated[str | None, Header()] = None):
    """Sign in (or sign up) with a Google account. New accounts pick Farmer / Buyer and add their mobile
    number, village and FPO on the next screens."""
    s = get_settings()
    ip = client_ip(request) or "unknown"
    if not await hit("google_ip", ip, s.otp_requests_per_ip_per_hour * 4, 3600):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many sign-in attempts. Try again later.")
    try:
        claims = await google_auth.verify_id_token(body.credential)
    except google_auth.GoogleTokenError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e)) from None
    sub, email = str(claims["sub"]), str(claims["email"]).strip().lower()
    user = await User.find_one(User.googleSub == sub)
    is_new = user is None
    if user is None:
        admins = {e.strip().lower() for e in s.super_admin_emails}
        role = "super_admin" if email in admins else None
        name = (claims.get("name") or "").strip()[:120] or None
        try:
            user = await User(googleSub=sub, email=email, name=name, role=role,
                              language="en" if (claims.get("locale") or "").startswith("en") else "te").insert()
        except DuplicateKeyError:  # two tabs signing up at once
            user = await User.find_one(User.googleSub == sub)
            is_new = False
        else:
            await audit(user.id, "user.created", "users", user.id, after={"email": email, "role": role, "via": "google"},
                        ip=client_ip(request))
    if user.status != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account suspended. Contact your FPO.")
    if user.email != email:
        user.email = email
    user.lastLoginAt = utcnow()
    await user.save()
    await audit(user.id, "auth.login", "users", user.id, after={"via": "google"}, ip=client_ip(request))
    return await _issue(user, response, x_client or "web", request, is_new=is_new)


@router.post("/refresh", response_model=TokenOut)
async def refresh(request: Request, response: Response, body: RefreshIn | None = None,
                  hr_refresh: Annotated[str | None, Cookie()] = None,
                  x_client: Annotated[str | None, Header()] = None):
    token = (body.refreshToken if body else None) or hr_refresh
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No refresh token")
    sess = await AuthSession.find_one(AuthSession.tokenHash == hash_refresh(token))
    if sess is None or sess.expiresAt < utcnow():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")
    # Rotate: atomically revoke this token first. If it was already revoked, this is a reuse of a
    # rotated token → assume theft and end every session in the family.
    res = await AuthSession.get_pymongo_collection().update_one(
        {"_id": sess.id, "revokedAt": None}, {"$set": {"revokedAt": utcnow()}})
    if res.modified_count == 0:
        await AuthSession.get_pymongo_collection().update_many(
            {"familyId": sess.familyId, "revokedAt": None}, {"$set": {"revokedAt": utcnow()}})
        await audit(sess.userId, "auth.refresh_reuse_detected", "auth_sessions", sess.familyId,
                    ip=client_ip(request))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session revoked")
    user = await User.get(sess.userId)
    if user is None or user.status != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account suspended")
    out = await _issue(user, response, x_client or sess.client, request, family=sess.familyId)
    return out


@router.post("/logout", status_code=204)
async def logout(response: Response, body: RefreshIn | None = None,
                 hr_refresh: Annotated[str | None, Cookie()] = None, user: User = Depends(current_user)):
    token = (body.refreshToken if body else None) or hr_refresh
    if token:
        sess = await AuthSession.find_one(AuthSession.tokenHash == hash_refresh(token),
                                          AuthSession.userId == user.id)
        if sess:
            await AuthSession.find(AuthSession.familyId == sess.familyId).update({"$set": {"revokedAt": utcnow()}})
    response.delete_cookie(COOKIE, path="/api/v1/auth")
    await audit(user.id, "auth.logout", "users", user.id)
    response.status_code = 204
    return response
