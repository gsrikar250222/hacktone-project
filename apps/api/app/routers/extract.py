"""Speech → form fields. The app sends what the farmer said; DARE returns only what it heard, with the words it
heard it in, and lists what is still missing. The farmer reviews and edits every value before anything is saved."""
from __future__ import annotations

from typing import Literal

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator

from ..deps import current_user
from ..models import Fpo, User
from ..services.extract import extract
from ..services.ratelimit import hit

router = APIRouter(prefix="/api/v1", tags=["voice"])


class ExtractIn(BaseModel):
    form: Literal["registration", "listing"]
    transcript: str | None = Field(default=None, max_length=4000)
    voiceToken: str | None = Field(default=None, max_length=4000)  # from /uploads/voice: uses its transcript
    language: Literal["te", "en"] = "te"

    @model_validator(mode="after")
    def _one(self):
        if not (self.transcript and self.transcript.strip()) and not self.voiceToken:
            raise ValueError("Send what the farmer said (transcript) or a voice upload token")
        return self


class FieldOut(BaseModel):
    value: str | float | int
    evidence: str


class PromptOut(BaseModel):
    field: str
    te: str
    en: str


class ExtractOut(BaseModel):
    provider: str
    transcript: str
    fields: dict[str, FieldOut]
    missing: list[str]
    prompts: list[PromptOut]


@router.post("/extract", response_model=ExtractOut)
async def extract_fields(body: ExtractIn, user: User = Depends(current_user)):
    if not await hit("extract", str(user.id), 60, 3600):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests; type the details instead")
    text = (body.transcript or "").strip()
    if not text and body.voiceToken:
        from ..security import read_upload_token
        try:
            claims = read_upload_token(body.voiceToken, user.id, "voice")
        except jwt.InvalidTokenError as e:
            raise HTTPException(422, "Upload expired or not yours; record again") from e
        text = (claims["x"].get("transcript") or "").strip()
        if not text:
            raise HTTPException(422, "Speech could not be turned into text; please type the details")
    fpos = [(str(f.id), f.name) for f in await Fpo.find_all().to_list()] if body.form == "registration" else []
    r = extract(body.form, text, fpos)
    return ExtractOut(transcript=text, **r)
