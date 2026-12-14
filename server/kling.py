from __future__ import annotations

import mimetypes
import random
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urljoin

import httpx

import config
import admin_store

TERMINAL = frozenset({"success", "failed", "canceled"})
RETRYABLE_HTTP = frozenset({429, 500, 502, 503, 504})
NO_RETRY_JOB = frozenset({"POLICY_VIOLATION_NO_REFUND", "MOTION_NO_CHARACTER", "MOTION_VIDEO_TOO_SHORT"})
_request_context: ContextVar[tuple[int | None, int, str | None] | None] = ContextVar(
    "kling_request_context", default=None
)


@contextmanager
def use_context(client_key_id: int, provider_key_id: int, run_id: str) -> Iterator[None]:
    token = _request_context.set((client_key_id, provider_key_id, run_id))
    try:
        yield
    finally:
        _request_context.reset(token)


@contextmanager
def use_provider_key(provider_key_id: int) -> Iterator[None]:
    token = _request_context.set((None, provider_key_id, None))
    try:
        yield
    finally:
        _request_context.reset(token)


def record_video_fee(amount: Any) -> None:
    context = _request_context.get()
    if not context or context[0] is None or context[2] is None or amount is None:
        return
    try:
        cost = float(amount)
    except (TypeError, ValueError):
        return
    if cost < 0:
        return
    client_key_id, provider_key_id, run_id = context
    admin_store.record_usage(
        run_id, client_key_id, provider_key_id, video_fee_vnd=cost,
    )


class KlingError(Exception):
    def __init__(self, status: int, code: str, message: str, retry_after: float = 0):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after


def _headers(idempotency: str | None = None) -> dict[str, str]:
    context = _request_context.get()
    api_key = admin_store.get_provider_secret(context[1]) if context else config.KLING_API_KEY
    h = {"Authorization": f"Bearer {api_key or ''}"}
    if idempotency:
        h["Idempotency-Key"] = idempotency
    return h


def _parse_error(res: httpx.Response) -> KlingError:
    code, msg = "UNKNOWN", res.reason_phrase
    try:
        body = res.json()
        err = body.get("error") or {}
        code = err.get("code") or code
        msg = err.get("message") or msg
    except Exception:
        pass
    retry = 0.0
    if res.status_code == 429:
        try:
            retry = float(res.headers.get("Retry-After") or 5)
        except ValueError:
            retry = 5.0
    return KlingError(res.status_code, code, msg, retry)


def request(
    method: str,
    path: str,
    *,
    json: Any = None,
    files: Any = None,
    idempotency: str | None = None,
    timeout: float = 120,
) -> Any:
    url = urljoin(config.KLING_BASE_URL + "/", path.lstrip("/"))
    backoff = 1.0
    for attempt in range(8):
        headers = _headers(idempotency)
        if json is not None:
            headers["Content-Type"] = "application/json"
        context = _request_context.get()
        if context and context[0] is not None and context[2] is not None:
            admin_store.record_usage(
                context[2], context[0], context[1], requests=1,
            )
        with httpx.Client(timeout=timeout) as client:
            res = client.request(method, url, headers=headers, json=json, files=files)
        if context and context[0] is not None and context[2] is not None:
            admin_store.record_usage(
                context[2], context[0], context[1], responses=1,
            )
        if res.status_code in RETRYABLE_HTTP or (
            res.status_code == 409
            and _safe_code(res) == "IDEMPOTENCY_IN_PROGRESS"
        ):
            wait = _parse_error(res).retry_after or backoff
            time.sleep(wait + random.random() * 0.4)
            backoff = min(backoff * 2, 60)
            continue
        if not res.is_success:
            raise _parse_error(res)
        if res.status_code == 204:
            return None
        return res.json()
    raise KlingError(429, "RATE_LIMITED", "too many retries")


def _safe_code(res: httpx.Response) -> str:
    try:
        return (res.json().get("error") or {}).get("code") or ""
    except Exception:
        return ""


def upload_path(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    data = path.read_bytes()
    files = [("files", (path.name, data, mime))]
    body = request("POST", "/api/v1/ext/uploads", files=files, timeout=180)
    objects = body.get("objects") or []
    if not objects:
        raise KlingError(500, "UPLOAD_FAILED", "empty upload response")
    return objects[0]["objectKey"]


def prices() -> list:
    url = urljoin(config.KLING_BASE_URL + "/", "api/v1/prices")
    with httpx.Client(timeout=30) as client:
        res = client.get(url)
        res.raise_for_status()
        data = res.json()
    return data if isinstance(data, list) else []


def video_catalog() -> dict:
    rows = prices()
    rules = []
    models: dict[str, str] = {}
    for r in rows:
        if not r.get("enabled"):
            continue
        op = r.get("operation") or ""
        if op not in {"text-to-video", "image-to-video", "omni-reference"}:
            continue
        if r.get("motionControl") or r.get("audio"):
            continue
        mid = str(r.get("model") or "").strip()
        if not mid:
            continue
        desc = (r.get("description") or r.get("descriptionEn") or "").strip()
        if mid not in models:
            models[mid] = desc
        dur = int(r.get("durationSeconds") or 0)
        if dur <= 0:
            continue
        rules.append({
            "model": mid,
            "operation": op,
            "durationSeconds": dur,
            "aspectRatio": r.get("aspectRatio") or "*",
            "resolution": r.get("resolution") or "720p",
            "audio": bool(r.get("audio")),
            "tailImage": bool(r.get("tailImage")),
            "textToVideo": bool(r.get("textToVideo")),
            "description": desc,
        })
    labels = [f"{m} — {d}" if d else m for m, d in models.items()]
    return {
        "models": list(models.keys()),
        "labels": labels,
        "rules": rules,
    }


def quote(payload: dict) -> dict:
    return request("POST", "/api/v1/ext/batches/quote", json=payload)


def create_batch(payload: dict, idempotency: str) -> dict:
    return request("POST", "/api/v1/ext/batches", json=payload, idempotency=idempotency)


def get_job(job_id: int) -> dict:
    return request("GET", f"/api/v1/ext/jobs/{job_id}")


def video_url(job_id: int) -> str:
    body = request("GET", f"/api/v1/ext/jobs/{job_id}/video-url")
    return body["url"]


def wallet() -> dict:
    return request("GET", "/api/v1/ext/wallet")


def system_status() -> dict:
    url = urljoin(config.KLING_BASE_URL + "/", "api/v1/system/status")
    with httpx.Client(timeout=20) as client:
        res = client.get(url)
        res.raise_for_status()
        return res.json()


def image_url(job_id: int, index: int = 0) -> str:
    q = f"?index={index}" if index else ""
    body = request("GET", f"/api/v1/ext/jobs/{job_id}/image-url{q}")
    return body["url"]


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=180, follow_redirects=True) as client:
        res = client.get(url)
        res.raise_for_status()
        dest.write_bytes(res.content)


def generate_image(
    prompt: str,
    *,
    settings: dict | None = None,
    image_paths: list[Path] | None = None,
    idempotency: str | None = None,
    timeout: int = 120,
) -> tuple[int, dict]:
    """Tạo ảnh bằng provider hiện có; trả (job_id, settings đã dùng)."""
    prompt = (prompt or "").strip()
    if not prompt:
        raise KlingError(422, "EMPTY_PROMPT", "Thiếu prompt tạo ảnh")
    used = {
        "model": str((settings or {}).get("model") or "kolors-4.0"),
        "resolution": "2k",
        "durationSeconds": 0,
    }
    aspect = (settings or {}).get("aspectRatio")
    if aspect:
        used["aspectRatio"] = str(aspect)
    keys = [upload_path(path) for path in (image_paths or [])[:10]]
    qbody: dict[str, Any] = {
        "jobType": "image_generation",
        "imageCount": 1,
        "prompt": prompt,
        "settings": used,
    }
    if keys:
        qbody["imageKeys"] = keys
    quote(qbody)
    body = dict(qbody)
    batch = create_batch(body, idempotency or str(uuid.uuid4()))
    jobs = batch.get("jobs") or []
    if not jobs:
        raise KlingError(500, "NO_JOB", "batch empty")
    return int(jobs[0]["id"]), used


def wait_job(job_id: int, timeout_sec: int, on_tick=None) -> dict:
    deadline = time.time() + timeout_sec
    last = {}
    while time.time() < deadline:
        last = get_job(job_id)
        status = last.get("status") or ""
        if on_tick:
            on_tick(status, last.get("etaMs"))
        if status in TERMINAL:
            return last
        time.sleep(8)
    raise KlingError(504, "TIMEOUT", "job wait exceeded")
