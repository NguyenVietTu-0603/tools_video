from __future__ import annotations

import json
import os
from pathlib import Path


def settings_path() -> Path:
    base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    d = base / "StudioChuoiShot"
    d.mkdir(parents=True, exist_ok=True)
    return d / "settings.json"


def load() -> dict:
    p = settings_path()
    if not p.is_file():
        return {"serverUrl": "http://127.0.0.1:8787", "clientKey": ""}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        data = {}
    return {
        "serverUrl": (data.get("serverUrl") or "http://127.0.0.1:8787").rstrip("/"),
        "clientKey": data.get("clientKey") or "",
    }


def save(server_url: str, client_key: str) -> Path:
    p = settings_path()
    payload = {
        "serverUrl": (server_url or "").strip().rstrip("/"),
        "clientKey": (client_key or "").strip(),
    }
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return p
