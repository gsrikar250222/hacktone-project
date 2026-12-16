"""Shared conversation pieces used by every role module: confirmations (with step-up for FPO high-risk
actions), small parsers, media download, and helpers for lists."""
from __future__ import annotations

import asyncio
import logging
import re
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from ..config import get_settings
from ..integrations import whatsapp as wa
from ..models import utcnow
from .core import Ctx, new_id

log = logging.getLogger("harvest.whatsapp")
IST = timezone(timedelta(hours=5, minutes=30))

# op name -> handler(ctx, args). A confirmation stores only the op name and its arguments on the contact;
# the button carries a one-time nonce, so an old or forged button can never run anything.
OPS: dict[str, Callable[[Ctx, dict], Awaitable[None]]] = {}


def op(name: str):
    def deco(fn):
        OPS[name] = fn
        return fn
    return deco


async def confirm(ctx: Ctx, summary: str, op_name: str, args: dict, risk: str = "normal",
                  yes: str | None = None) -> None:
    nonce = new_id()[:10]
    ctx.contact.data = {**ctx.contact.data, "pending": {"nonce": nonce, "op": op_name, "args": args, "risk": risk}}
    await ctx.buttons(ctx.t("confirm_q", summary=summary),
                      [(f"ok:{nonce}", yes or ctx.t("confirm")), (f"no:{nonce}", ctx.t("cancel"))])


# ── parsing ───────────────────────────────────────────────────────────────
def number(text: str) -> float | None:
    m = re.search(r"(\d+(?:[.,]\d+)?)", text or "")
    return float(m.group(1).replace(",", ".")) if m else None


def qty_kg(text: str) -> int | None:
    from ..services.extract import extract_listing
    ex = extract_listing(text).fields.get("qtyKg")
    if ex:
        return int(ex["value"])
    n = number(text)
    if n is None:
        return None
    low = text.lower()
    if re.search(r"\b(t|tonnes?|tons?)\b|టన్ను", low):
        return int(n * 1000)
    if re.search(r"quintal|క్వింటా", low):
        return int(n * 100)
    return int(n)


def grade_map(text: str) -> dict[str, float]:
    """'A 20 B 15 C 10' → {'A': 20, 'B': 15, 'C': 10}; a single number applies to A and B."""
    pairs = re.findall(r"\b([ABCabc])\s*[:=]?\s*(\d+(?:\.\d+)?)", text or "")
    if pairs:
        return {g.upper(): float(v) for g, v in pairs}
    n = number(text)
    return {"A": n, "B": n} if n is not None else {}


def split3(text: str) -> dict[str, float] | None:
    nums = re.findall(r"\d+(?:\.\d+)?", text or "")
    if len(nums) != 3:
        return None
    a, b, c = (float(x) for x in nums)
    return {"A": a, "B": b, "C": c} if abs(a + b + c - 100) <= 0.5 else None


def today() -> date:
    return datetime.now(IST).date()


def parse_date(text: str) -> str | None:
    m = re.search(r"\b(\d{1,2})[-/.](\d{1,2})(?:[-/.](\d{2,4}))?\b", text or "")
    if not m:
        return None
    d, mo = int(m.group(1)), int(m.group(2))
    y = int(m.group(3)) if m.group(3) else today().year
    y = y + 2000 if y < 100 else y
    try:
        out = date(y, mo, d)
    except ValueError:
        return None
    if not m.group(3) and out < today() - timedelta(days=60):  # "05-01" typed in December means next year
        out = date(y + 1, mo, d)
    return out.isoformat()


def rel_day(days: int) -> str:
    return (today() + timedelta(days=days)).isoformat()


def nice_date(iso: str | None, ctx: Ctx) -> str:
    if not iso:
        return ctx.t("not_set")
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    if d == today():
        return ctx.t("today")
    if d == today() + timedelta(days=1):
        return ctx.t("tomorrow")
    return d.strftime("%d-%m-%Y")


def rupees(paise_or_rupees: float, paise: bool = False) -> str:
    v = paise_or_rupees / 100 if paise else paise_or_rupees
    return f"{v:,.0f}"


def kg(v: float | None) -> str:
    if v is None:
        return "-"
    return f"{v / 1000:g} t" if v >= 1000 and v % 100 == 0 else f"{v:,.0f} kg"


def short(s: str | None, n: int = 24) -> str:
    s = s or ""
    return s if len(s) <= n else s[: n - 1] + "…"


# ── media ─────────────────────────────────────────────────────────────────
AUDIO_OK = {"audio/ogg", "audio/mpeg", "audio/mp4", "audio/aac", "audio/amr", "audio/wav", "audio/webm", "audio/m4a"}


async def fetch_media(ctx: Ctx) -> tuple[bytes, str] | None:
    ib = ctx.inbound
    if not ib or not ib.media_id:
        return None
    try:
        data, mime = await wa.get_wa_client().download_media(ib.media_id)
    except wa.WhatsAppError as e:
        log.warning("media download failed: %s", e)
        await ctx.say(ctx.t("media_failed"))
        return None
    return data, (mime or ib.mime or "").split(";")[0].strip().lower()


async def to_supported_audio(data: bytes, mime: str) -> tuple[bytes, str]:
    """WhatsApp voice notes are OGG/Opus, which Whisper-compatible servers and Bhashini accept. With
    WHATSAPP_AUDIO_CONVERT=wav and ffmpeg installed they are converted to 16 kHz mono WAV first; AMR (old
    phones) is always converted when ffmpeg is there, because no STT provider here accepts it."""
    want_wav = get_settings().whatsapp_audio_convert == "wav" or mime == "audio/amr"
    ffmpeg = shutil.which("ffmpeg")
    if not want_wav or not ffmpeg:
        return data, ("audio/ogg" if mime == "audio/opus" else mime)
    out = await asyncio.to_thread(_ffmpeg_wav, ffmpeg, data)
    return (out, "audio/wav") if out else (data, mime)


def _ffmpeg_wav(ffmpeg: str, data: bytes) -> bytes | None:
    import subprocess
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d, "in"), Path(d, "out.wav")
        src.write_bytes(data)
        try:
            proc = subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "16000",
                                   "-t", "300", str(dst)], timeout=60, check=False)
        except subprocess.TimeoutExpired:
            return None
        return dst.read_bytes() if proc.returncode == 0 and dst.exists() else None


def ext(mime: str) -> str:
    from ..integrations.storage import ALLOWED_TYPES
    return ALLOWED_TYPES.get(mime, "bin")


def now_iso() -> str:
    return utcnow().isoformat()
