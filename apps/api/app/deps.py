"""Request dependencies: current user + role-based access control."""
from __future__ import annotations

from collections.abc import Callable

import jwt
from beanie import PydanticObjectId
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import get_settings
from .models import Buyer, Farmer, User
from .security import decode_access
from .services.ratelimit import hit

bearer = HTTPBearer(auto_error=False)


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


async def current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in", headers={"WWW-Authenticate": "Bearer"})
    try:
        claims = decode_access(creds.credentials)
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired",
                            headers={"WWW-Authenticate": "Bearer"}) from None
    user = await User.get(PydanticObjectId(claims["sub"]))
    if user is None or user.status != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account suspended or removed")
    if request.method not in ("GET", "HEAD", "OPTIONS") and \
            not await hit("write_user", str(user.id), get_settings().writes_per_user_per_minute, 60):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many changes in a minute; wait and try again",
                            headers={"Retry-After": "60"})
    return user


def require_roles(*roles: str) -> Callable:
    async def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role: {', '.join(roles)}")
        return user
    return dep


FPO_ROLES = ("fpo_admin", "fpo_staff", "super_admin")


async def current_farmer(user: User = Depends(require_roles("farmer"))) -> tuple[User, Farmer]:
    farmer = await Farmer.find_one(Farmer.userId == user.id)
    if farmer is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Finish farmer onboarding first")
    return user, farmer


async def current_buyer(user: User = Depends(require_roles("buyer"))) -> tuple[User, Buyer]:
    buyer = await Buyer.find_one(Buyer.userId == user.id)
    if buyer is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Finish buyer onboarding first")
    return user, buyer
