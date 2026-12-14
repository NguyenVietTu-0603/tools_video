from __future__ import annotations

import json
import mimetypes
import time
from pathlib import Path

import httpx


class ApiError(Exception):
    pass


def _err_text(r: httpx.Response) -> str:
    try:
        body = r.json()
        d = body.get("detail")
        if isinstance(d, str) and d:
            return d
        return json.dumps(body, ensure_ascii=False)[:400]
    except Exception:
        return (r.text or f"HTTP {r.status_code}")[:400]


class Factory:
    def __init__(self, base: str, token: str):
        self.base = (base or "").rstrip("/")
        self.token = token or ""

    def _h(self) -> dict[str, str]:
        t = (self.token or "").strip()
        return {
            "Authorization": f"Bearer {t}",
            "X-Studio-Token": t,
        }

    def catalog(self) -> dict:
        with httpx.Client(timeout=20) as c:
            r = c.get(self.base + "/v1/catalog", headers=self._h())
        if r.status_code >= 400:
            raise ApiError(_err_text(r))
        return r.json()

    def generate_ideas(self, payload: dict) -> dict:
        return self._assistant_post("/v1/assistant/ideas", payload)

    def generate_storyboard(self, payload: dict) -> dict:
        return self._assistant_post("/v1/assistant/storyboard", payload)

    def generate_production_concepts(self, payload: dict) -> dict:
        return self._assistant_post("/v1/assistant/production/concepts", payload)

    def generate_production_script(self, payload: dict) -> dict:
        return self._assistant_post("/v1/assistant/production/script", payload)

    def optimize_production_script(self, payload: dict) -> dict:
        return self._assistant_post("/v1/assistant/production/script/optimize", payload)

    def edit_production_script(self, payload: dict) -> dict:
        return self._assistant_post("/v1/assistant/production/script/edit", payload)

    def analyze_production_reference(self, payload: dict) -> dict:
        return self._assistant_post("/v1/assistant/production/reference/analyze", payload)

    def synthesize_production_references(self, payload: dict) -> dict:
        return self._assistant_post("/v1/assistant/production/reference/synthesize", payload)

    def generate_production_bible(self, document_id: str, payload: dict) -> dict:
        if document_id not in {"characters", "environments", "visual_style"}:
            raise ValueError("Loại Visual Bible không hợp lệ.")
        return self._assistant_post(
            f"/v1/assistant/production/bible/{document_id}/generate",
            payload,
        )

    def regenerate_production_bible_item(self, document_id: str, payload: dict) -> dict:
        if document_id not in {"characters", "environments"}:
            raise ValueError("Chỉ có thể tạo lại từng Character hoặc Environment.")
        return self._assistant_post(
            f"/v1/assistant/production/bible/{document_id}/item/regenerate",
            payload,
        )

    def generate_production_shot_plan(self, payload: dict) -> dict:
        return self._assistant_post("/v1/assistant/production/shots/plan", payload)

    def regenerate_production_shot(self, payload: dict) -> dict:
        return self._assistant_post("/v1/assistant/production/shots/regenerate", payload)

    def list_voices(self) -> dict:
        with httpx.Client(timeout=30) as c:
            r = c.get(self.base + "/v1/voice/list", headers=self._h())
        if r.status_code >= 400:
            raise ApiError(_err_text(r))
        return r.json()

    def synthesize_voice(self, payload: dict) -> tuple[bytes, dict]:
        with httpx.Client(timeout=180) as c:
            r = c.post(self.base + "/v1/voice/synthesize", headers=self._h(), json=payload)
        if r.status_code >= 400:
            raise ApiError(_err_text(r))
        try:
            metadata = json.loads(r.headers.get("X-Voice-Metadata") or "{}")
        except ValueError:
            metadata = {}
        return r.content, metadata

    def _assistant_post(self, path: str, payload: dict) -> dict:
        with httpx.Client(timeout=400) as c:
            r = c.post(self.base + path, headers=self._h(), json=payload)
        if r.status_code >= 400:
            raise ApiError(_err_text(r))
        return r.json()

    def health(self) -> dict:
        with httpx.Client(timeout=15) as c:
            r = c.get(self.base + "/health")
            r.raise_for_status()
            return r.json()

    def create_run(self, config: dict, parts: list[tuple[str, Path]]) -> str:
        files = []
        handles = []
        try:
            for ident, path in parts:
                mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                fh = path.open("rb")
                handles.append(fh)
                files.append(("files", (f"{ident}__{path.name}", fh, mime)))
            data = {"config": json.dumps(config, ensure_ascii=False)}
            with httpx.Client(timeout=180) as c:
                r = c.post(self.base + "/v1/runs", headers=self._h(), data=data, files=files)
            if r.status_code >= 400:
                raise ApiError(_err_text(r))
            return r.json()["id"]
        finally:
            for fh in handles:
                fh.close()

    def resume_run(self, run_id: str, config: dict | None, parts: list[tuple[str, Path]]) -> dict:
        files = []
        handles = []
        try:
            for ident, path in parts:
                mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                fh = path.open("rb")
                handles.append(fh)
                files.append(("files", (f"{ident}__{path.name}", fh, mime)))
            data = {"config": json.dumps(config or {}, ensure_ascii=False)}
            with httpx.Client(timeout=180) as c:
                r = c.post(self.base + f"/v1/runs/{run_id}/resume", headers=self._h(), data=data, files=files)
            if r.status_code >= 400:
                raise ApiError(_err_text(r))
            return r.json()
        finally:
            for fh in handles:
                fh.close()

    def get_run(self, run_id: str) -> dict:
        with httpx.Client(timeout=30) as c:
            r = c.get(self.base + f"/v1/runs/{run_id}", headers=self._h())
        if r.status_code >= 400:
            raise ApiError(_err_text(r))
        return r.json()

    def download(self, run_id: str, name: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=180, follow_redirects=True) as c:
            r = c.get(self.base + f"/v1/runs/{run_id}/files/{name}", headers=self._h())
        if r.status_code >= 400:
            raise ApiError(_err_text(r))
        dest.write_bytes(r.content)

    def wait(self, run_id: str, on_log) -> dict:
        seen = 0
        while True:
            st = self.get_run(run_id)
            logs = st.get("log") or []
            while seen < len(logs):
                on_log(logs[seen])
                seen += 1
            status = st.get("status")
            if status in {"success", "failed", "needs_edit"}:
                return st
            time.sleep(3)
