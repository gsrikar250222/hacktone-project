"""Voice notes and lot photos.

Before a case exists (the SOS flow), the farmer uploads to /uploads/voice and /uploads/photo. Each call stores
the file, runs speech-to-text or photo grading, and returns a signed upload token; POST /cases takes the tokens
back, so the stored keys and AI suggestions always come from the server. After a case exists, files can be
added with /cases/{id}/voice and /cases/{id}/photos.
"""
from __future__ import annotations

import logging
import uuid

import jwt
from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from pydantic import BaseModel

from ..config import get_settings
from ..deps import client_ip, current_farmer, current_user, require_roles
from ..integrations.grading import get_grader
from ..integrations.storage import ALLOWED_TYPES, get_storage, verify_local_signature
from ..integrations.stt import get_stt
from ..models import PhotoKind, User
from ..schemas import CaseOut
from ..security import read_upload_token, upload_token
from ..services.audit import audit
from ..services.cases import case_out, load_case_for, merge_grade

log = logging.getLogger("harvest.uploads")
router = APIRouter(prefix="/api/v1", tags=["uploads"])

MAGIC = {"image/jpeg": [b"\xff\xd8\xff"], "image/png": [b"\x89PNG"], "image/webp": [b"RIFF"]}


class GradeSuggestion(BaseModel):
    A: float
    B: float
    C: float
    confidence: float
    model: str
    notes: str | None = None


class VoiceUploadOut(BaseModel):
    token: str
    url: str
    transcript: str | None
    provider: str


class PhotoUploadOut(BaseModel):
    token: str
    url: str
    grade: GradeSuggestion | None
    provider: str


async def _read(file: UploadFile, kind: str) -> tuple[bytes, str]:
    ct = (file.content_type or "").split(";")[0].strip().lower()
    if ct not in ALLOWED_TYPES or not ct.startswith(kind):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"Unsupported file type '{ct}'")
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File too large")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    if ct in MAGIC and not any(data.startswith(m) for m in MAGIC[ct]):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "File content does not match its type")
    return data, ct


def _key(prefix: str, kind: str, ct: str) -> str:
    return f"{prefix}/{kind}/{uuid.uuid4().hex}.{ALLOWED_TYPES[ct]}"


async def _transcribe(data: bytes, ct: str, language: str) -> tuple[str | None, dict]:
    stt = get_stt()
    try:
        t = await stt.transcribe(data, ct, language)
    except Exception as e:  # speech-to-text is a convenience; the farmer can always type
        log.warning("stt failed: %s", e)
        return None, {"provider": stt.name, "error": "unavailable"}
    return (t.text if t else None), {"provider": stt.name, "model": t.model if t else None}


async def _grade(images: list[tuple[bytes, str]], crop: str) -> GradeSuggestion | None:
    try:
        r = await get_grader().grade(images, crop)
    except Exception as e:
        log.warning("grading failed: %s", e)
        return None
    return GradeSuggestion(**r.__dict__) if r else None


@router.post("/uploads/voice", response_model=VoiceUploadOut, status_code=201)
async def upload_voice(file: UploadFile = File(...), language: str = Form("te"),
                       user: User = Depends(require_roles("farmer"))):
    """Any farmer account, also one still registering (voice registration fills the sign-up form)."""
    data, ct = await _read(file, "audio")
    key = _key(f"uploads/{user.id}", "voice", ct)
    await get_storage().put(key, data, ct)
    text, meta = await _transcribe(data, ct, language if language in ("te", "en", "hi") else "te")
    token = upload_token(user.id, "voice", key, {"transcript": text, **meta})
    return VoiceUploadOut(token=token, url=get_storage().signed_url(key), transcript=text, provider=meta["provider"])


@router.post("/uploads/photo", response_model=PhotoUploadOut, status_code=201)
async def upload_photo(file: UploadFile = File(...), crop: str = Form("Tomato", max_length=40),
                       kind: PhotoKind = Form("full_lot"), fu=Depends(current_farmer)):
    user, _ = fu
    data, ct = await _read(file, "image")
    key = _key(f"uploads/{user.id}", "photo", ct)
    await get_storage().put(key, data, ct)
    # Only lot photos are graded; a scale or packaging photo says nothing about quality.
    grade = await _grade([(data, ct)], crop) if kind in ("full_lot", "close_up") else None
    token = upload_token(user.id, "photo", key, {"grade": grade.model_dump() if grade else None, "kind": kind})
    return PhotoUploadOut(token=token, url=get_storage().signed_url(key), grade=grade, provider=get_grader().name)


def verify_tokens(user: User, voice_token: str | None, photo_tokens: list[str]) -> tuple[dict | None, list[dict]]:
    try:
        voice = read_upload_token(voice_token, user.id, "voice") if voice_token else None
        photos = [read_upload_token(t, user.id, "photo") for t in photo_tokens]
    except jwt.InvalidTokenError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Upload expired or not yours; upload again") from e
    return voice, photos


# ── files added to an existing case ───────────────────────────────────────
@router.post("/cases/{case_id}/voice", response_model=CaseOut)
async def case_voice(case_id: PydanticObjectId, request: Request, file: UploadFile = File(...),
                     language: str = Form("te"), user: User = Depends(current_user)):
    case = await load_case_for(user, case_id)
    data, ct = await _read(file, "audio")
    key = _key(f"cases/{case.id}", "voice", ct)
    await get_storage().put(key, data, ct)
    text, meta = await _transcribe(data, ct, language if language in ("te", "en", "hi") else "te")
    case.voiceNoteUrl = key
    case.transcriptSource = {**meta, "suggested": text, "editedByFarmer": False}
    if not case.transcript and text:
        case.transcript = text
    await case.save()
    await audit(user.id, "case.voice_added", "rescue_cases", case.id, after={"key": key, **meta}, ip=client_ip(request))
    return await case_out(case)


@router.post("/cases/{case_id}/photos", response_model=CaseOut)
async def case_photos(case_id: PydanticObjectId, request: Request, files: list[UploadFile] = File(...),
                      user: User = Depends(current_user)):
    case = await load_case_for(user, case_id)
    if len(files) > 4 or len(case.photos) + len(files) > 8:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Too many photos (4 per upload, 8 per case)")
    images = [await _read(f, "image") for f in files]
    keys = []
    for data, ct in images:
        key = _key(f"cases/{case.id}", "photo", ct)
        await get_storage().put(key, data, ct)
        keys.append(key)
    case.photos = [*case.photos, *keys]
    before = case.aiGrade.model_dump() if case.aiGrade else None
    if not (case.aiGrade and case.aiGrade.correctedByFarmer and case.aiGrade.model != "farmer_manual"):
        suggestion = await _grade(images, case.crop)
        if suggestion:
            farmer = ({k: getattr(case.aiGrade, k) for k in "ABC"}
                      if case.aiGrade and case.aiGrade.model == "farmer_manual" else None)
            case.aiGrade = merge_grade(farmer, suggestion.model_dump())
    await case.save()
    await audit(user.id, "case.photos_added", "rescue_cases", case.id, {"aiGrade": before},
                {"keys": keys, "aiGrade": case.aiGrade.model_dump() if case.aiGrade else None}, client_ip(request))
    return await case_out(case)


class TranscriptIn(BaseModel):
    transcript: str


@router.patch("/cases/{case_id}/transcript", response_model=CaseOut)
async def edit_transcript(case_id: PydanticObjectId, body: TranscriptIn, request: Request,
                          user: User = Depends(current_user)):
    case = await load_case_for(user, case_id)
    before = case.transcript
    case.transcript = body.transcript.strip()[:4000] or None
    if case.transcriptSource:
        case.transcriptSource = {**case.transcriptSource, "editedByFarmer": True}
    await case.save()
    await audit(user.id, "case.transcript_edited", "rescue_cases", case.id, {"transcript": before},
                {"transcript": case.transcript}, client_ip(request))
    return await case_out(case)


# ── signed downloads for the local/memory backends (S3 serves its own presigned URLs) ──
@router.get("/files/{key:path}", include_in_schema=False)
async def get_file(key: str, exp: int = Query(...), sig: str = Query(...)):
    if get_settings().storage_backend == "s3" or not verify_local_signature(key, exp, sig):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    st = get_storage()
    try:
        data = await st.get(key)
    except (FileNotFoundError, ValueError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found") from None
    return Response(data, media_type=st.content_type(key), headers={"Cache-Control": "private, max-age=300"})
