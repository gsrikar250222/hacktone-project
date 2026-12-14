"""Speech-to-text for the farmer's voice note (Telugu first). The transcript is a suggestion: the farmer
can always edit it before the case is created, and the edited text is what gets stored.

  none      no transcription (the farmer types or picks details)
  whisper   any Whisper-compatible POST /audio/transcriptions endpoint (self-hosted faster-whisper, etc.)
  bhashini  Bhashini / Dhruva ASR pipeline (Government of India)
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Protocol

import httpx

from .http import http


class SttError(RuntimeError):
    pass


@dataclass
class Transcript:
    text: str
    provider: str
    model: str | None
    language: str


class SpeechToText(Protocol):
    name: str

    async def transcribe(self, audio: bytes, content_type: str, language: str = "te") -> Transcript | None: ...


class NoStt:
    name = "none"

    async def transcribe(self, audio: bytes, content_type: str, language: str = "te") -> Transcript | None:
        return None


class FakeStt:
    """Tests only."""

    name = "fake"

    def __init__(self, text: str) -> None:
        self.text = text

    async def transcribe(self, audio: bytes, content_type: str, language: str = "te") -> Transcript | None:
        return Transcript(self.text, "fake", None, language)


class WhisperStt:
    name = "whisper"

    def __init__(self, url: str, api_key: str | None, model: str, client: httpx.AsyncClient | None = None) -> None:
        self.url, self.api_key, self.model, self.client = url.rstrip("/"), api_key, model, client

    async def transcribe(self, audio: bytes, content_type: str, language: str = "te") -> Transcript | None:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        ext = content_type.split("/")[-1].replace("x-", "")
        async with http(self.client, timeout=60) as c:
            r = await c.post(f"{self.url}/audio/transcriptions", headers=headers,
                             files={"file": (f"voice.{ext}", audio, content_type)},
                             data={"model": self.model, "language": language, "response_format": "json"})
        if r.status_code != 200:
            raise SttError(f"whisper {r.status_code}: {r.text[:200]}")
        text = (r.json().get("text") or "").strip()
        return Transcript(text, self.name, self.model, language) if text else None


class BhashiniStt:
    name = "bhashini"
    FORMATS = {"audio/wav": "wav", "audio/x-wav": "wav", "audio/mpeg": "mp3", "audio/ogg": "ogg",
               "audio/webm": "webm", "audio/m4a": "m4a", "audio/mp4": "m4a", "audio/x-m4a": "m4a"}

    def __init__(self, url: str, api_key: str, service_id: str | None, client: httpx.AsyncClient | None = None):
        self.url, self.api_key, self.service_id, self.client = url, api_key, service_id, client

    async def transcribe(self, audio: bytes, content_type: str, language: str = "te") -> Transcript | None:
        config = {"language": {"sourceLanguage": language}, "audioFormat": self.FORMATS.get(content_type, "wav"),
                  "samplingRate": 16000}
        if self.service_id:
            config["serviceId"] = self.service_id
        body = {"pipelineTasks": [{"taskType": "asr", "config": config}],
                "inputData": {"audio": [{"audioContent": base64.b64encode(audio).decode()}]}}
        async with http(self.client, timeout=60) as c:
            r = await c.post(self.url, json=body, headers={"Authorization": self.api_key})
        if r.status_code != 200:
            raise SttError(f"bhashini {r.status_code}: {r.text[:200]}")
        try:
            text = r.json()["pipelineResponse"][0]["output"][0]["source"].strip()
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise SttError("bhashini: unexpected response") from e
        return Transcript(text, self.name, self.service_id, language) if text else None


_stt: SpeechToText | None = None


def get_stt() -> SpeechToText:
    global _stt
    if _stt is None:
        from ..config import get_settings
        s = get_settings()
        if s.stt_provider == "whisper":
            if not s.whisper_api_url:
                raise RuntimeError("WHISPER_API_URL is not set")
            _stt = WhisperStt(s.whisper_api_url, s.whisper_api_key, s.whisper_model)
        elif s.stt_provider == "bhashini":
            if not s.bhashini_api_key:
                raise RuntimeError("BHASHINI_API_KEY is not set")
            _stt = BhashiniStt(s.bhashini_inference_url, s.bhashini_api_key, s.bhashini_asr_service_id)
        else:
            _stt = NoStt()
    return _stt


def set_stt(stt: SpeechToText) -> None:
    global _stt
    _stt = stt
