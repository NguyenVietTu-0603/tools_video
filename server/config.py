from __future__ import annotations

import os
import re
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
ENV_PATH = ROOT / ".env"

KLING_BASE_URL = "https://klinggiare.com"
KLING_API_KEY = ""
GEMINI_API_KEY = ""
GEMINI_MODEL = "gemini-3.8-flash"
GEMINI_TIMEOUT_SEC = 180
ELEVENLABS_API_KEY = ""
ELEVENLABS_MODEL = "eleven_multilingual_v2"
STUDIO_TOKEN = ""
HOST = "127.0.0.1"
PORT = 8787
DATA_DIR = ROOT / "data" / "runs"
PUBLIC_URL = ""
POLL_SEC = 8
JOB_WAIT_SEC = 1800
MAX_RETRY = 2
VIDEO_PRICE_VND = 300


def reload() -> None:
    global KLING_BASE_URL, KLING_API_KEY, GEMINI_API_KEY, GEMINI_MODEL
    global GEMINI_TIMEOUT_SEC
    global STUDIO_TOKEN, HOST, PORT, DATA_DIR, JOB_WAIT_SEC
    global ELEVENLABS_API_KEY, ELEVENLABS_MODEL
    global PUBLIC_URL
    load_dotenv(ENV_PATH, override=True)
    KLING_BASE_URL = os.getenv("KLING_BASE_URL", "https://klinggiare.com").rstrip("/")
    KLING_API_KEY = os.getenv("KLING_API_KEY", "").strip()
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
    GEMINI_TIMEOUT_SEC = int(os.getenv("GEMINI_TIMEOUT_SEC", "180"))
    ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "").strip()
    ELEVENLABS_MODEL = os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2").strip()
    STUDIO_TOKEN = os.getenv("STUDIO_TOKEN", "").strip()
    HOST = os.getenv("STUDIO_HOST", "127.0.0.1")
    PORT = int(os.getenv("STUDIO_PORT", "8787"))
    DATA_DIR = Path(os.getenv("STUDIO_DATA_DIR", str(ROOT / "data" / "runs")))
    JOB_WAIT_SEC = int(os.getenv("JOB_WAIT_TIMEOUT_SEC", str(30 * 60)))
    PUBLIC_URL = os.getenv("PUBLIC_URL", "").strip().rstrip("/")


def _upsert_env(updates: dict[str, str]) -> None:
    lines: list[str] = []
    if ENV_PATH.is_file():
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    keys_done = set()
    out: list[str] = []
    for line in lines:
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=", line)
        if m and m.group(1) in updates:
            k = m.group(1)
            out.append(f"{k}={updates[k]}")
            keys_done.add(k)
        else:
            out.append(line)
    for k, v in updates.items():
        if k not in keys_done:
            out.append(f"{k}={v}")
    text = "\n".join(out).rstrip() + "\n"
    ENV_PATH.write_text(text, encoding="utf-8")
    os.environ.update(updates)
    reload()


def save_keys(*, studio_token: str | None = None, kling_key: str | None = None) -> None:
    upd: dict[str, str] = {}
    if studio_token is not None and studio_token.strip():
        upd["STUDIO_TOKEN"] = studio_token.strip()
    if kling_key is not None and kling_key.strip():
        upd["KLING_API_KEY"] = kling_key.strip()
    if not upd:
        return
    if "KLING_BASE_URL" not in (ENV_PATH.read_text(encoding="utf-8") if ENV_PATH.is_file() else ""):
        upd.setdefault("KLING_BASE_URL", KLING_BASE_URL)
    _upsert_env(upd)


def mask(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "••••"
    return value[:4] + "…" + value[-4:]


reload()
