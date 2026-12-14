from __future__ import annotations

import json
from typing import Any

import httpx
from pydantic import BaseModel, Field

import config

API_ROOT = "https://api.elevenlabs.io"
TTS_PATH = "/v1/text-to-speech/{voice_id}"
VOICES_PATH = "/v1/voices"
MAX_TEXT_CHARS = 40_000


class ElevenLabsNotConfigured(RuntimeError):
    pass


class ElevenLabsAPIError(RuntimeError):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class VoiceSettings(BaseModel):
    stability: float = Field(default=0.5, ge=0, le=1)
    similarity_boost: float = Field(default=0.75, ge=0, le=1)
    style: float = Field(default=0, ge=0, le=1)
    use_speaker_boost: bool = True
    speed: float = Field(default=1.0, ge=0.7, le=1.2)


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    voice_id: str = Field(min_length=1, max_length=100)
    model_id: str | None = None
    settings: VoiceSettings = Field(default_factory=VoiceSettings)


def _api_key() -> str:
    key = config.ELEVENLABS_API_KEY
    if not key:
        raise ElevenLabsNotConfigured("Server chưa cấu hình ELEVENLABS_API_KEY")
    return key


def _check_voice_id(voice_id: str) -> str:
    voice_id = (voice_id or "").strip()
    if not voice_id or not all(c.isalnum() or c in "_-" for c in voice_id):
        raise ValueError("Voice ID không hợp lệ")
    return voice_id


def _handle(response: httpx.Response) -> None:
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail") or {}
            message = detail.get("message") if isinstance(detail, dict) else str(detail)
        except Exception:
            message = None
        raise ElevenLabsAPIError(
            response.status_code,
            f"ElevenLabs API trả lỗi HTTP {response.status_code}"
            + (f": {message}" if message else ""),
        )


def list_voices() -> list[dict[str, Any]]:
    key = _api_key()
    try:
        response = httpx.get(
            API_ROOT + VOICES_PATH,
            headers={"xi-api-key": key},
            timeout=30,
        )
    except httpx.HTTPError as exc:
        raise ElevenLabsAPIError(502, "Không kết nối được ElevenLabs API") from exc
    _handle(response)
    body = response.json()
    voices = []
    for item in body.get("voices", []):
        voices.append({
            "voice_id": item.get("voice_id"),
            "name": item.get("name"),
            "category": item.get("category"),
            "labels": item.get("labels") or {},
        })
    return voices


def synthesize(request: TTSRequest) -> tuple[bytes, dict[str, Any]]:
    key = _api_key()
    voice_id = _check_voice_id(request.voice_id)
    text = request.text.strip()
    if not text:
        raise ValueError("Văn bản voice-over không được để trống")
    model_id = (request.model_id or config.ELEVENLABS_MODEL or "").strip()
    if not model_id or not all(c.isalnum() or c in "._-" for c in model_id):
        raise ValueError("Model ElevenLabs không hợp lệ")
    payload = {
        "text": text,
        "model_id": model_id,
        "voice_settings": request.settings.model_dump()
        if hasattr(request.settings, "model_dump") else request.settings.dict(),
    }
    try:
        response = httpx.post(
            API_ROOT + TTS_PATH.format(voice_id=voice_id),
            headers={
                "xi-api-key": key,
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
            },
            content=json.dumps(payload).encode("utf-8"),
            timeout=180,
        )
    except httpx.TimeoutException as exc:
        raise ElevenLabsAPIError(504, "ElevenLabs phản hồi quá thời gian chờ") from exc
    except httpx.HTTPError as exc:
        raise ElevenLabsAPIError(502, "Không kết nối được ElevenLabs API") from exc
    _handle(response)
    audio = response.content
    if not audio:
        raise ElevenLabsAPIError(502, "ElevenLabs trả audio rỗng")
    metadata = {
        "model_id": model_id,
        "voice_id": voice_id,
        "chars": len(text),
        "bytes": len(audio),
        "content_type": response.headers.get("content-type", "audio/mpeg"),
    }
    return audio, metadata
