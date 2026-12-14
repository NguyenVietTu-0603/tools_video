from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import mimetypes
import os
import secrets
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

import httpx
import webview
from PIL import Image, UnidentifiedImageError

from studio import projects as P
from studio import production as Production
from studio import production_stages as ProductionStages
from studio import settings as S
from studio.ai_planner import video_job_from_storyboard
from studio.api import ApiError, Factory
from studio.job import (
    DEFAULT_VIDEO_MODE,
    VIDEO_MODES,
    Job,
    job_from_dict,
    job_to_dict,
    load_job,
    save_job,
)
from studio.window import StudioApp


def _extract_json_object(text: str) -> dict:
    """Tách một object JSON từ văn bản (chấp nhận ```json ... ``` hoặc lẫn lời giải thích)."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Nội dung JSON rỗng.")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else ""
        if cleaned.rstrip().endswith("```"):
            cleaned = cleaned.rstrip()[:-3]
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("Không tìm thấy JSON hợp lệ trong nội dung dán.") from None
        try:
            return json.loads(cleaned[start:end + 1])
        except json.JSONDecodeError as exc:
            raise ValueError(f"JSON không hợp lệ: {exc}") from exc


_MANUAL_ANALYSIS_CATEGORIES = (
    "character", "environment", "visual_style", "narrative_illustration",
)


def _unique_strings(values) -> list[str]:
    seen: list[str] = []
    for value in values:
        text = str(value).strip()
        if text and text not in seen:
            seen.append(text)
    return seen


def _synthesize_reference_analyses(
    analyses: list[dict],
    priorities: dict[str, list[str]],
) -> dict:
    """Tổng hợp cục bộ: giữ đặc điểm chung, đặc điểm riêng từng ảnh và khác biệt."""
    if not analyses:
        raise ValueError("Chưa có kết quả phân tích để tổng hợp.")
    priority_ids = {
        reference_id
        for group in ("character", "environment", "visual_style")
        for reference_id in priorities.get(group, [])
    }
    ordered = sorted(
        analyses,
        key=lambda item: 0 if item["reference_id"] in priority_ids else 1,
    )
    common: list[list[str]] = []
    specific: list[dict] = []
    for entry in ordered:
        analysis = entry.get("analysis") or {}
        traits: list[str] = []
        for category in _MANUAL_ANALYSIS_CATEGORIES:
            block = analysis.get(category) or {}
            traits.extend(block.get("observable") or [])
            traits.extend(block.get("inferred") or [])
        traits = _unique_strings(traits)
        specific.append({"reference_id": entry["reference_id"], "traits": traits})
        common.append(traits)
    shared = _unique_strings(
        item for traits in common for item in traits
        if all(item in other for other in common)
    ) if common else []
    specific_only = [
        item for entry in specific for item in entry["traits"] if item not in shared
    ]
    compatible = _unique_strings(specific_only)
    return {
        "common_traits": shared,
        "image_specific_traits": specific,
        "compatible_traits": compatible,
        "conflicting_traits": [],
        "do_not_combine": [],
        "recommendations": [],
    }


def _validate_manual_analysis(analysis: object, index: int) -> None:
    if not isinstance(analysis, dict):
        raise ValueError(f"analyses[{index}].analysis không hợp lệ.")
    if not str(analysis.get("summary") or "").strip():
        raise ValueError(f"analyses[{index}].analysis thiếu summary.")
    for category in _MANUAL_ANALYSIS_CATEGORIES:
        block = analysis.get(category)
        if not isinstance(block, dict):
            raise ValueError(f"analyses[{index}].analysis thiếu nhóm {category}.")
        for field in ("observable", "inferred", "recommendations"):
            values = block.get(field, [])
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                raise ValueError(
                    f"analyses[{index}].analysis.{category}.{field} phải là danh sách chuỗi.",
                )


_MEDIA_SUFFIXES = {".avif", ".bmp", ".gif", ".jpeg", ".jpg", ".mp4", ".png", ".webp"}
_PRODUCTION_IMAGE_SUFFIXES = {".bmp", ".jpeg", ".jpg", ".png", ".webp"}
_PRODUCTION_IMAGE_MAX_BYTES = 10 * 1024 * 1024
_PRODUCTION_IMAGE_MAX_PIXELS = 40_000_000


class MediaServer:
    def __init__(self) -> None:
        self._token = secrets.token_urlsafe(32)
        self._files: dict[str, Path] = {}
        self._file_ids: dict[tuple[str, int], str] = {}
        self._lock = threading.RLock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self._send_file()

            def do_HEAD(self) -> None:
                self._send_file(head_only=True)

            def log_message(self, _format: str, *_args) -> None:
                return

            def _send_file(self, head_only: bool = False) -> None:
                parts = urlsplit(self.path).path.strip("/").split("/")
                if (
                    len(parts) != 2
                    or not hmac.compare_digest(parts[0], owner._token)
                ):
                    self.send_error(404)
                    return
                with owner._lock:
                    file_path = owner._files.get(parts[1])
                if not file_path or not file_path.is_file():
                    self.send_error(404)
                    return
                try:
                    size = file_path.stat().st_size
                    start, end = 0, size - 1
                    partial = False
                    range_header = self.headers.get("Range")
                    if range_header:
                        unit, _, bounds = range_header.partition("=")
                        first, _, last = bounds.partition("-")
                        if unit != "bytes" or not first:
                            self.send_error(416)
                            return
                        start = int(first)
                        end = min(int(last), size - 1) if last else size - 1
                        if start > end or start >= size:
                            self.send_error(416)
                            return
                        partial = True
                    length = max(0, end - start + 1)
                    self.send_response(206 if partial else 200)
                    self.send_header(
                        "Content-Type",
                        mimetypes.guess_type(file_path.name)[0] or "application/octet-stream",
                    )
                    self.send_header("Content-Length", str(length))
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Cache-Control", "no-store")
                    if partial:
                        self.send_header(
                            "Content-Range", f"bytes {start}-{end}/{size}",
                        )
                    self.end_headers()
                    if head_only:
                        return
                    with file_path.open("rb") as stream:
                        stream.seek(start)
                        remaining = length
                        while remaining:
                            chunk = stream.read(min(64 * 1024, remaining))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            remaining -= len(chunk)
                except (OSError, ValueError, ConnectionError):
                    # Trình duyệt có thể đóng kết nối giữa chừng (vd. bấm Hủy tải
                    # hoặc chuyển trang). Không báo lỗi ngược lại socket đã đóng.
                    pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        self.base_url = f"http://127.0.0.1:{self._server.server_port}/{self._token}"

    def url_for(self, path: Path) -> str:
        resolved = Path(path).resolve(strict=True)
        if resolved.suffix.lower() not in _MEDIA_SUFFIXES or not resolved.is_file():
            raise ValueError("Định dạng file xem trước không được hỗ trợ.")
        cache_key = (str(resolved), resolved.stat().st_mtime_ns)
        with self._lock:
            file_id = self._file_ids.get(cache_key)
            if not file_id:
                file_id = secrets.token_urlsafe(18)
                self._files[file_id] = resolved
                self._file_ids[cache_key] = file_id
        return f"{self.base_url}/{file_id}"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


class ClientBridge:
    def __init__(self, media_server: MediaServer) -> None:
        self.media_server = media_server
        self._window = None
        self.project_dir: Path | None = None
        self.catalog: dict = {"models": [], "labels": [], "rules": []}
        self.catalog_loaded = False
        self._active_runs: set[tuple[str, int | None]] = set()
        self._active_production_ops: set[tuple[str, str]] = set()
        self._active_lock = threading.RLock()
        self._project_locks: dict[str, threading.RLock] = {}

    def bootstrap(self) -> dict:
        settings = S.load()
        return {
            "projects": self.list_projects(),
            "settings": {
                "serverUrl": settings.get("serverUrl", ""),
                "clientKeyConfigured": bool(settings.get("clientKey")),
            },
            "currentProject": None,
            "job": None,
            "production": None,
            "outputs": [],
            "catalog": self.catalog,
            "connection": {"state": "unknown", "message": "Chưa kiểm tra kết nối"},
        }

    def list_projects(self) -> list[dict]:
        projects = P.list_projects()
        projects.sort(key=lambda project: str(project.get("created") or ""), reverse=True)
        for project in projects:
            outputs = P.outputs(Path(project["folder"]))
            preview = next(
                (path for path in outputs if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}),
                None,
            ) or next((path for path in outputs if path.suffix.lower() == ".mp4"), None)
            project["previewUrl"] = self.media_server.url_for(preview) if preview else ""
            project["previewKind"] = (
                "video" if preview and preview.suffix.lower() == ".mp4" else "image"
            )
        return projects

    def get_snapshot(self) -> dict:
        current = self.project_dir
        project = None
        job = None
        production = None
        outputs: list[dict] = []
        if current and current.is_dir():
            meta_path = P.meta_path(current)
            if meta_path.is_file():
                project = json.loads(meta_path.read_text(encoding="utf-8"))
                project["folder"] = str(current)
                project["workflow"] = P.workflow(current)
            job = load_job(current)
            if project and project["workflow"] == "youtube_production":
                with self._lock_for(current):
                    production = Production.recover_interrupted_operations(
                        current,
                        self._production_ops_for(current),
                    )
                    if any(
                        block.get("status") in {"processing", "running"}
                        for block in production.get("m7", {}).get("shots", {}).values()
                    ):
                        production = ProductionStages.recover_video_generation(current)
            if job:
                outputs = [
                    {
                        "name": path.name,
                        "path": str(path),
                        "kind": "video" if path.suffix.lower() == ".mp4" else "image",
                        "url": self.media_server.url_for(path),
                    }
                    for path in P.outputs(current)
                ]
        return {
            "projects": self.list_projects(),
            "currentProject": project,
            "job": job_to_dict(job) if job else None,
            "production": production,
            "outputs": outputs,
            "catalog": self.catalog,
            "activeRuns": self._active_runs_for_current(),
        }

    def open_project(self, folder: str) -> dict:
        project = self._project_path(folder)
        if not P.meta_path(project).is_file():
            raise ValueError("Không tìm thấy dự án này.")
        self.project_dir = project
        return self.get_snapshot()

    def create_project(
        self,
        name: str,
        workflow: str,
        shot_count: int,
        video_mode: str = DEFAULT_VIDEO_MODE,
    ) -> dict:
        if workflow not in P.SUPPORTED_WORKFLOWS:
            raise ValueError("Workflow này chưa được hỗ trợ.")
        if workflow in P.VIDEO_WORKFLOWS and video_mode not in VIDEO_MODES:
            raise ValueError("Chế độ tạo video không hợp lệ.")
        project = P.create(name, workflow, int(shot_count), video_mode)
        self.project_dir = project
        return self.get_snapshot()

    def delete_project(self, folder: str) -> dict:
        project = self._project_path(folder)
        with self._active_lock:
            if any(key[0] == str(project) for key in self._active_runs):
                raise ValueError("Không thể xóa dự án khi đang có tác vụ chạy.")
        P.delete(project)
        if self.project_dir == project:
            self.project_dir = None
        return self.get_snapshot()

    def save_project(self, data: dict) -> dict:
        project = self._require_project()
        incoming = job_from_dict(data)
        current = load_job(project) or Job(output_dir=str(project))
        meta = json.loads(P.meta_path(project).read_text(encoding="utf-8"))
        if incoming.shot_count != current.shot_count:
            raise ValueError("Số lượng shot/video được cố định khi tạo dự án.")
        if incoming.video_mode != current.video_mode:
            raise ValueError("Chế độ tạo video được cố định khi tạo dự án.")
        for shot in incoming.shots:
            for frame in (shot.start, shot.end):
                for image_path in frame.paths:
                    path = Path(image_path)
                    if not path.is_file() or path.suffix.lower() not in {
                        ".bmp", ".jpeg", ".jpg", ".png", ".webp",
                    }:
                        raise ValueError(f"Ảnh tham chiếu không hợp lệ: {path.name}")
        incoming.output_dir = str(project)
        incoming.shot_count = int(meta.get("shot_count") or current.shot_count)
        incoming.run_id = current.run_id
        incoming.status = current.status
        incoming.current_step = current.current_step
        incoming.log = current.log
        for index, shot in enumerate(incoming.shots):
            shot.run_id = current.shots[index].run_id
            shot.status = current.shots[index].status
        lock = self._lock_for(project)
        with lock:
            save_job(incoming, project)
        return {"saved": True}

    def select_images(self) -> list[str]:
        if not self._window:
            raise RuntimeError("Cửa sổ ứng dụng chưa sẵn sàng.")
        paths = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=("Ảnh (*.png;*.jpg;*.jpeg;*.webp;*.bmp)",),
        )
        return list(paths or [])

    def media_url(self, file_path: str) -> str:
        path = Path(file_path).resolve(strict=True)
        project_root = P.root().resolve()
        if not path.is_relative_to(project_root):
            job = load_job(self._require_project())
            referenced = {
                Path(candidate).resolve()
                for shot in (job.shots if job else [])
                for frame in (shot.start, shot.end)
                for candidate in frame.paths
            }
            if path not in referenced:
                raise ValueError("File này không thuộc dự án hiện tại.")
        return self.media_server.url_for(path)

    def open_project_folder(self) -> None:
        project = self._require_project()
        os.startfile(str(project))  # type: ignore[attr-defined]

    def save_settings(self, server_url: str, client_key: str = "") -> dict:
        current = S.load()
        key = client_key.strip() or current.get("clientKey", "")
        path = S.save(server_url, key)
        return {
            "serverUrl": server_url.strip().rstrip("/"),
            "clientKeyConfigured": bool(key),
            "savedTo": str(path),
        }

    def check_connection(self) -> dict:
        settings = S.load()
        if not settings.get("clientKey"):
            return {
                "state": "disconnected",
                "message": "Chưa nhập key client.",
                "catalog": self.catalog,
            }
        try:
            api = Factory(settings["serverUrl"], settings["clientKey"])
            health = api.health()
            catalog = api.catalog()
            self.catalog = catalog
            self.catalog_loaded = True
            ready = bool(health.get("ready"))
            return {
                "state": "connected" if ready else "unavailable",
                "message": "Server sẵn sàng" if ready else "Server chưa sẵn sàng",
                "catalog": catalog,
            }
        except Exception as exc:
            return {
                "state": "error",
                "message": str(exc),
                "catalog": self.catalog,
            }

    def get_catalog_options(self, workflow: str, video_mode: str) -> dict:
        models = []
        rules = self.catalog.get("rules") or []
        for label in self.catalog.get("labels") or self.catalog.get("models") or []:
            model = str(label).split(" — ", 1)[0].strip()
            if any(
                str(rule.get("model")) == model
                and self._rule_supports(workflow, video_mode, rule)
                for rule in rules
            ):
                models.append(str(label))
        filtered = [rule for rule in rules if self._rule_supports(workflow, video_mode, rule)]
        return {"models": models, "rules": filtered}

    def run_project(self) -> dict:
        project = self._require_project()
        workflow = P.workflow(project)
        if workflow == "batch_video":
            raise ValueError("Hãy chạy từng video riêng trong danh sách shot.")
        if workflow not in {"transition_video", "single_video"}:
            raise ValueError("Workflow này chưa có chức năng tạo video.")
        job = load_job(project)
        if not job:
            raise ValueError("Không tìm thấy dữ liệu dự án.")
        self._validate(project, job)
        return self._launch(project, None, resume=False)

    def resume_project(self) -> dict:
        project = self._require_project()
        job = load_job(project)
        if not job or not job.run_id:
            raise ValueError("Dự án này chưa có lượt trên server để tiếp tục.")
        return self._launch(project, None, resume=True)

    def run_shot(self, shot_index: int) -> dict:
        project = self._require_project()
        if P.workflow(project) != "batch_video":
            raise ValueError("Chỉ workflow video song song chạy từng shot riêng.")
        job = load_job(project)
        if not job or not 0 <= int(shot_index) < len(job.shots):
            raise ValueError("Shot không hợp lệ.")
        return self._launch(project, int(shot_index), resume=False)

    def resume_shot(self, shot_index: int) -> dict:
        project = self._require_project()
        job = load_job(project)
        if not job or not 0 <= int(shot_index) < len(job.shots):
            raise ValueError("Shot không hợp lệ.")
        shot = job.shots[int(shot_index)]
        if not shot.run_id:
            raise ValueError("Shot này chưa có lượt trên server để tiếp tục.")
        return self._launch(project, int(shot_index), resume=True)

    def _launch(self, project: Path, shot_index: int | None, resume: bool) -> dict:
        key = (str(project), shot_index)
        with self._active_lock:
            if key in self._active_runs:
                raise ValueError("Tác vụ này đang chạy.")
            self._active_runs.add(key)
        try:
            job = load_job(project)
            if not job:
                raise ValueError("Không tìm thấy dữ liệu dự án.")
            indexes = [shot_index] if shot_index is not None else None
            self._validate(project, job, indexes)
            config, parts = StudioApp._payload(
                SimpleNamespace(project_dir=project, job=job),
                indexes,
            )
            lock = self._lock_for(project)
            with lock:
                if shot_index is None:
                    if not resume:
                        job.run_id = ""
                    job.status = "running"
                else:
                    shot = job.shots[shot_index]
                    if not resume:
                        shot.run_id = ""
                    shot.status = "running"
                job.output_dir = str(project)
                save_job(job, project)
                P.save_meta(project, status="running")
            run_id = job.run_id if shot_index is None else job.shots[shot_index].run_id
            thread = threading.Thread(
                target=self._run_worker,
                args=(project, shot_index, resume, run_id, config, parts),
                daemon=True,
            )
            thread.start()
        except Exception:
            with self._active_lock:
                self._active_runs.discard(key)
            raise
        return {"started": True, "resuming": resume, "snapshot": self.get_snapshot()}

    def _run_worker(
        self,
        project: Path,
        shot_index: int | None,
        resume: bool,
        run_id: str,
        config: dict,
        parts: list[tuple[str, Path]],
    ) -> None:
        key = (str(project), shot_index)
        out = project
        try:
            settings = S.load()
            api = Factory(settings["serverUrl"], settings["clientKey"])
            if not api.health().get("ready"):
                raise ApiError("Máy chủ chưa sẵn sàng.")
            if resume and run_id:
                api.resume_run(run_id, config, parts)
                self._append_log(project, shot_index, "Tiếp tục lượt trên server.")
            else:
                run_id = api.create_run(config, parts)
                self._store_run_id(project, shot_index, run_id)
                self._append_log(project, shot_index, "Đã gửi lượt lên server.")
            state = api.wait(
                run_id,
                lambda message: self._append_log(project, shot_index, message),
            )
            status = state.get("status") or "failed"
            if shot_index is None:
                self._download_outputs(api, run_id, state, out)
            else:
                self._download_shot_outputs(api, run_id, state, out, shot_index)
            lock = self._lock_for(project)
            with lock:
                job = load_job(project) or Job(output_dir=str(project))
                if shot_index is None:
                    job.run_id = run_id
                    job.status = status
                    job.current_step = state.get("step") or ""
                else:
                    job.shots[shot_index].run_id = run_id
                    job.shots[shot_index].status = status
                    statuses = [shot.status for shot in job.shots]
                    if all(item == "success" for item in statuses):
                        job.status = "success"
                    elif any(item in {"running", "queued"} for item in statuses):
                        job.status = "running"
                    elif any(item == "needs_edit" for item in statuses):
                        job.status = "needs_edit"
                    elif any(item == "failed" for item in statuses):
                        job.status = "failed"
                    else:
                        job.status = "idle"
                save_job(job, project)
                P.save_meta(project, status=job.status)
        except Exception as exc:
            self._append_log(project, shot_index, f"Lỗi — {exc}")
            with self._lock_for(project):
                job = load_job(project) or Job(output_dir=str(project))
                if shot_index is None:
                    job.status = "failed"
                else:
                    job.shots[shot_index].status = "failed"
                    job.status = (
                        "running" if any(
                            i != shot_index and shot.status in {"running", "queued"}
                            for i, shot in enumerate(job.shots)
                        ) else "failed"
                    )
                save_job(job, project)
                P.save_meta(project, status=job.status)
        finally:
            with self._active_lock:
                self._active_runs.discard(key)

    def _download_outputs(self, api: Factory, run_id: str, state: dict, out: Path) -> None:
        for key in (state.get("files") or {}):
            dest = out / f"{key}.png"
            if key.endswith("_video") or key == "full":
                dest = out / ("full.mp4" if key == "full" else f"{key}.mp4")
            api.download(run_id, key, dest)
            self._append_log(out, None, f"Đã tải {dest.name}")

    def _download_shot_outputs(
        self,
        api: Factory,
        run_id: str,
        state: dict,
        out: Path,
        shot_index: int,
    ) -> None:
        files = state.get("files") or {}
        destinations = {
            "shot1_start": out / f"shot{shot_index + 1}_start.png",
            "shot1_end": out / f"shot{shot_index + 1}_end.png",
            "shot1_video": out / f"shot{shot_index + 1}_video.mp4",
        }
        for key, destination in destinations.items():
            if key in files:
                api.download(run_id, key, destination)
                self._append_log(out, shot_index, f"Đã tải {destination.name}")

    def _append_log(self, project: Path, shot_index: int | None, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        text = f"[{timestamp}] {message}"
        with self._lock_for(project):
            job = load_job(project) or Job(output_dir=str(project))
            job.log.append(text)
            if shot_index is not None:
                job.shots[shot_index].status = "running"
            save_job(job, project)

    def _store_run_id(self, project: Path, shot_index: int | None, run_id: str) -> None:
        with self._lock_for(project):
            job = load_job(project) or Job(output_dir=str(project))
            if shot_index is None:
                job.run_id = run_id
            else:
                job.shots[shot_index].run_id = run_id
            save_job(job, project)

    def get_ai_plan(self) -> dict:
        project = self._require_project()
        if P.workflow(project) != "ai_video":
            raise ValueError("Hãy mở dự án trợ lý AI.")
        path = project / "ai_plan.json"
        if not path.is_file():
            return {}
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Không đọc được kế hoạch đã lưu: {exc}") from exc
        if not isinstance(state, dict):
            raise ValueError("File kế hoạch có định dạng không hợp lệ.")
        return state

    def save_ai_plan(self, state: dict) -> dict:
        project = self._require_project()
        if P.workflow(project) != "ai_video":
            raise ValueError("Hãy mở dự án trợ lý AI.")
        path = project / "ai_plan.json"
        temporary = path.with_suffix(".tmp")
        try:
            temporary.write_text(
                json.dumps(state, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temporary.replace(path)
        except OSError as exc:
            raise ValueError(f"Không lưu được kế hoạch: {exc}") from exc
        return {"saved": True}

    def save_production_inputs(self, folder: str, inputs: dict) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            Production.save_inputs(project, inputs)
            return Production.snapshot(project)

    def approve_production_stage(self, folder: str, stage_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            Production.approve_stage(project, stage_id)
            return Production.snapshot(project)

    def generate_production_concepts(self, folder: str, concept_count: int = 3) -> dict:
        project = self._production_project_path(folder)
        state = self._begin_production_operation(project, "concepts")
        payload = dict(state["inputs"])
        payload.pop("reference_images", None)
        payload["concept_count"] = concept_count
        try:
            result = self._factory().generate_production_concepts(payload)
            with self._lock_for(project):
                return Production.record_concepts(project, result.get("concepts"))
        except (ApiError, ValueError, httpx.HTTPError):
            with self._lock_for(project):
                Production.fail_concept_generation(project)
            raise
        finally:
            self._finish_production_operation(project, "concepts")

    def select_production_concept(self, folder: str, concept_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.select_concept(project, concept_id)

    def generate_production_script(self, folder: str) -> dict:
        project = self._production_project_path(folder)
        state = self._begin_production_operation(project, "script")
        payload = dict(state["inputs"])
        payload.pop("reference_images", None)
        payload["target_duration"] = (
            state["script"].get("target_duration")
            or state["inputs"].get("target_duration", "")
        )
        payload["selected_concept"] = state["selected_concept"]
        try:
            result = self._factory().generate_production_script(payload)
            with self._lock_for(project):
                return Production.record_script_generation(project, result.get("sections"))
        except (ApiError, ValueError, httpx.HTTPError):
            with self._lock_for(project):
                Production.fail_script_generation(project)
            raise
        finally:
            self._finish_production_operation(project, "script")

    def optimize_production_script(self, folder: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            state = Production.snapshot(project)
        if not state.get("selected_concept") or not state.get("script_sections"):
            raise ValueError("Chọn concept và tạo kịch bản trước khi tối ưu thời lượng.")
        payload = dict(state["inputs"])
        payload.pop("reference_images", None)
        payload["target_duration"] = (
            state["script"].get("target_duration")
            or state["inputs"].get("target_duration", "")
        )
        payload["selected_concept"] = state["selected_concept"]
        payload["sections"] = state["script_sections"]
        return self._factory().optimize_production_script(payload)

    def save_production_script(
        self,
        folder: str,
        sections: list[dict],
        source: str = "manual",
        note: str = "",
    ) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.save_script(project, sections, source, note)

    def set_production_script_target_duration(
        self,
        folder: str,
        target_duration: str,
    ) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.set_script_target_duration(project, target_duration)

    def edit_production_script_section(self, payload: dict) -> dict:
        project = self._production_project_path(str(payload.get("folder") or ""))
        with self._lock_for(project):
            state = Production.snapshot(project)
        selected_concept = state.get("selected_concept")
        if not selected_concept:
            raise ValueError("Chọn concept trước khi yêu cầu AI chỉnh sửa.")
        request = {
            key: value
            for key, value in state["inputs"].items()
            if key != "reference_images"
        }
        request["target_duration"] = (
            state["script"].get("target_duration")
            or state["inputs"].get("target_duration", "")
        )
        request.update({
            "selected_concept": selected_concept,
            "sections": payload.get("sections"),
            "target_section_id": payload.get("target_section_id"),
            "operation": payload.get("operation"),
            "custom_instruction": payload.get("custom_instruction", ""),
            "selected_text": payload.get("selected_text", ""),
        })
        return self._factory().edit_production_script(request)

    def submit_production_script_for_approval(self, folder: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.submit_script_for_approval(project)

    def approve_production_script(self, folder: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.approve_script(project)

    def get_production_script_version(self, folder: str, version_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.script_version(project, version_id)

    def compare_production_script_versions(
        self,
        folder: str,
        left_version_id: str,
        right_version_id: str,
    ) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.compare_script_versions(
                project,
                left_version_id,
                right_version_id,
            )

    def restore_production_script_version(self, folder: str, version_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.restore_script_version(project, version_id)

    def import_production_references(self, folder: str) -> list[dict[str, str]]:
        project = self._production_project_path(folder)
        if not self._window:
            raise RuntimeError("Cửa sổ ứng dụng chưa sẵn sàng.")
        selected = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=("Ảnh (*.png;*.jpg;*.jpeg;*.webp;*.bmp)",),
        )
        if not selected:
            return []

        destination_dir = project / "assets" / "references"
        destination_dir.mkdir(parents=True, exist_ok=True)
        imported = []
        for selected_path in selected:
            source = Path(selected_path).resolve(strict=True)
            if not source.is_file() or source.suffix.lower() not in {
                ".bmp", ".jpeg", ".jpg", ".png", ".webp",
            }:
                raise ValueError(f"Ảnh tham khảo không hợp lệ: {source.name}")
            reference_id = uuid.uuid4().hex
            destination = destination_dir / f"{reference_id}_{source.name}"
            shutil.copy2(source, destination)
            imported.append({
                "id": reference_id,
                "name": source.name,
                "path": destination.relative_to(project).as_posix(),
            })
        return imported

    def sync_production_references(self, folder: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            state = Production.snapshot(project)
            metadata = [
                self._production_reference_metadata(project, reference)
                for reference in state["inputs"]["reference_images"]
            ]
            return Production.sync_m3_references(project, metadata)

    def remove_production_reference(self, folder: str, reference_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            state = Production.snapshot(project)
            reference = next(
                (
                    item for item in state["inputs"]["reference_images"]
                    if item["id"] == reference_id
                ),
                None,
            )
            if reference is None:
                raise ValueError("Không tìm thấy ảnh tham khảo trong project.")
            image_path = (project / reference["path"]).resolve(strict=True)
            if not image_path.is_relative_to(project.resolve()) or not image_path.is_file():
                raise ValueError("Ảnh tham khảo không thuộc project hoặc không tồn tại.")
            temporary_path = image_path.with_name(f".{uuid.uuid4().hex}.deleting")
            try:
                image_path.replace(temporary_path)
                inputs = dict(state["inputs"])
                inputs["reference_images"] = [
                    item for item in state["inputs"]["reference_images"]
                    if item["id"] != reference_id
                ]
                saved = Production.save_inputs(project, inputs)
            except (OSError, ValueError) as exc:
                if temporary_path.exists() and not image_path.exists():
                    temporary_path.replace(image_path)
                if isinstance(exc, ValueError):
                    raise
                raise ValueError(f"Không xóa được ảnh tham khảo: {exc}") from exc
            try:
                temporary_path.unlink()
            except OSError as exc:
                raise ValueError(
                    f"Ảnh đã bị gỡ khỏi project nhưng chưa xóa được file tạm: {exc}"
                ) from exc
            return Production.snapshot(project)

    def synthesize_production_references(self, folder: str) -> dict:
        """Tổng hợp cục bộ kết quả phân tích ảnh (không gọi API)."""
        project = self._production_project_path(folder)
        state = Production.snapshot(project)
        analyses = []
        for image_id, image in state["m3"]["images"].items():
            if not image.get("active"):
                continue
            version = next(
                (item for item in image["analysis_versions"]
                 if item["id"] == image.get("current_analysis_id")),
                None,
            )
            if version is None:
                raise ValueError("Phân tích một hoặc nhiều ảnh tham khảo chưa hoàn tất.")
            analyses.append({
                "reference_id": image_id,
                "name": image["metadata"].get("name", image_id),
                "analysis": version["result"],
            })
        with self._lock_for(project):
            Production.begin_reference_synthesis(project)
            result = _synthesize_reference_analyses(
                analyses, state["m3"]["priorities"],
            )
            return Production.record_reference_synthesis(
                project, result, state["m3"]["priorities"],
            )

    def build_manual_reference_prompt(self, folder: str) -> dict:
        """Trả master prompt + danh sách ảnh tham chiếu để phân tích thủ công."""
        project = self._production_project_path(folder)
        state = self.sync_production_references(folder)
        references = state["inputs"]["reference_images"]
        if not references:
            raise ValueError("Chưa có ảnh tham khảo để phân tích.")
        setup = {
            key: value for key, value in state["inputs"].items() if key != "reference_images"
        }
        lines = [
            "Bạn là chuyên gia phân tích hình ảnh tham chiếu cho quy trình sản xuất video YouTube.",
            "Tôi sẽ gửi kèm danh sách ảnh tham khảo. Hãy phân tích DUY NHẤT từng ảnh được mô tả,",
            "tách rõ: observable (nhìn thấy trực tiếp), inferred (suy luận, nêu mức không chắc chắn),",
            "recommendations (đề xuất sáng tạo). Phân tích 4 nhóm: character, environment,",
            "visual_style, narrative_illustration. Không khẳng định suy luận như sự thật; không tự tạo",
            "nhân vật/bối cảnh không có bằng chứng trong ảnh, cấu hình dự án hoặc kịch bản.",
            "Dùng đúng ngôn ngữ của cấu hình dự án. Danh sách rỗng nếu không đủ căn cứ.",
            "",
            "CẤU HÌNH DỰ ÁN:",
            json.dumps(setup, ensure_ascii=False, indent=2),
        ]
        concept = state.get("selected_concept")
        if concept:
            lines += ["", "CONCEPT ĐÃ CHỌN:", json.dumps(concept, ensure_ascii=False, indent=2)]
        sections = state.get("script_sections") or []
        if sections:
            lines += ["", "KỊCH BẢN:", json.dumps(sections, ensure_ascii=False, indent=2)]
        lines += [
            "",
            "DANH SÁCH ẢNH (gửi kèm đúng thứ tự, mỗi ảnh có reference_id):",
        ]
        for index, reference in enumerate(references, 1):
            metadata = self._production_reference_metadata(project, reference)
            lines.append(
                f"{index}. reference_id={reference['id']} | name={reference['name']} | "
                f"kích thước {metadata['width']}x{metadata['height']} | {metadata['mime_type']}"
            )
        lines += [
            "",
            "ĐẦU RA: chỉ trả về MỘT khối JSON hợp lệ, không giải thích ngoài JSON, theo cấu trúc:",
            "{",
            '  "analyses": [',
            "    {",
            '      "reference_id": "<id của ảnh>",',
            '      "name": "<tên file ảnh>",',
            '      "analysis": {',
            '        "summary": "<tóm tắt>",',
            '        "character": {"observable": [], "inferred": [], "recommendations": []},',
            '        "environment": {"observable": [], "inferred": [], "recommendations": []},',
            '        "visual_style": {"observable": [], "inferred": [], "recommendations": []},',
            '        "narrative_illustration": {"observable": [], "inferred": [], "recommendations": []}',
            "      }",
            "    }",
            "  ]",
            "}",
            "Mỗi ảnh trong danh sách cần đúng một mục trong analyses, cùng reference_id và name.",
        ]
        return {
            "prompt": "\n".join(lines),
            "references": [
                {"id": reference["id"], "name": reference["name"], "path": reference["path"]}
                for reference in references
            ],
        }

    def import_manual_reference_analysis(self, folder: str, text: str) -> dict:
        """Nhập JSON phân tích thủ công, tổng hợp cục bộ và chuyển sang Visual Bible."""
        project = self._production_project_path(folder)
        payload = _extract_json_object(text)
        analyses = payload.get("analyses") if isinstance(payload, dict) else None
        if not isinstance(analyses, list) or not analyses:
            raise ValueError("JSON thiếu danh sách analyses.")
        state = self.sync_production_references(folder)
        ordered_ids = [item["id"] for item in state["inputs"]["reference_images"]]
        name_to_id = {
            str(item["name"]): item["id"] for item in state["inputs"]["reference_images"]
        }
        known = set(ordered_ids)
        resolved: list[tuple[str, dict]] = []
        used: set[str] = set()
        unresolved: list[int] = []
        for index, entry in enumerate(analyses):
            if not isinstance(entry, dict):
                raise ValueError(f"Mục analyses[{index}] không hợp lệ.")
            analysis = entry.get("analysis")
            _validate_manual_analysis(analysis, index)
            reference_id = str(entry.get("reference_id") or "")
            if reference_id not in known:
                reference_id = name_to_id.get(str(entry.get("name") or ""), "")
            if reference_id in known and reference_id not in used:
                used.add(reference_id)
                resolved.append((reference_id, analysis))
            else:
                unresolved.append(index)
                resolved.append(("", analysis))
        remaining = [item for item in ordered_ids if item not in used]
        if unresolved and len(unresolved) == len(remaining):
            # Khớp theo thứ tự khi ảnh được thêm lại nên ID đã đổi.
            for index, reference_id in zip(unresolved, remaining):
                resolved[index] = (reference_id, resolved[index][1])
                used.add(reference_id)
            unresolved = []
        if unresolved:
            missing = ", ".join(
                str(analyses[index].get("reference_id") or "?") for index in unresolved
            )
            raise ValueError(
                f"Không tìm thấy ảnh tham khảo: {missing}. "
                f"ID hợp lệ hiện tại: {', '.join(ordered_ids) or 'chưa có'}. "
                "Hãy tạo lại master prompt để lấy ID mới.",
            )
        references = {item["id"]: item for item in state["inputs"]["reference_images"]}
        imported: list[dict] = []
        for reference_id, analysis in resolved:
            _mime_type, _image_data, fingerprint = self._production_reference_image(
                project, references[reference_id],
            )
            with self._lock_for(project):
                current = Production.load(project)
                image = (current["m3"]["images"].get(reference_id) or {})
                if image.get("status") != "analyzing":
                    Production.begin_reference_analysis(project, reference_id)
                state = Production.record_reference_analysis(
                    project, reference_id, fingerprint, analysis,
                )
            imported.append({"reference_id": reference_id, "analysis": analysis})
        with self._lock_for(project):
            state = Production.snapshot(project)
            if not state["m3"]["images"] or not all(
                image.get("status") == "analysis_completed"
                and not image.get("stale")
                and image.get("current_analysis_id")
                for image in state["m3"]["images"].values()
                if image.get("active")
            ):
                raise ValueError(
                    "Còn ảnh tham khảo chưa có kết quả phân tích. "
                    "Hãy nhập JSON cho tất cả ảnh trước khi chuyển bước.",
                )
            Production.begin_reference_synthesis(project)
            result = _synthesize_reference_analyses(
                imported, state["m3"]["priorities"],
            )
            Production.record_reference_synthesis(
                project, result, state["m3"]["priorities"],
            )
            return Production.approve_reference_analysis(project)

    def synthesize_production_references(self, folder: str) -> dict:
        """Tổng hợp cục bộ kết quả phân tích ảnh (không gọi API)."""
        project = self._production_project_path(folder)
        state = Production.snapshot(project)
        analyses = []
        for image_id, image in state["m3"]["images"].items():
            if not image.get("active"):
                continue
            version = next(
                (item for item in image["analysis_versions"]
                 if item["id"] == image.get("current_analysis_id")),
                None,
            )
            if version is None:
                raise ValueError("Phân tích một hoặc nhiều ảnh tham khảo chưa hoàn tất.")
            analyses.append({
                "reference_id": image_id,
                "name": image["metadata"].get("name", image_id),
                "analysis": version["result"],
            })
        with self._lock_for(project):
            Production.begin_reference_synthesis(project)
            result = _synthesize_reference_analyses(
                analyses, state["m3"]["priorities"],
            )
            return Production.record_reference_synthesis(
                project, result, state["m3"]["priorities"],
            )

    def set_production_reference_priorities(
        self,
        folder: str,
        priorities: dict[str, list[str]],
    ) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.set_reference_priorities(project, priorities)

    def approve_production_reference_analysis(self, folder: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.approve_reference_analysis(project)

    def generate_production_bible(self, folder: str, document_id: str) -> dict:
        project = self._production_project_path(folder)
        if document_id not in {"characters", "environments", "visual_style"}:
            raise ValueError("Loại Visual Bible không hợp lệ.")
        operation = f"m3:bible:{document_id}"
        self._begin_m3_operation(project, operation)
        started = False
        try:
            with self._lock_for(project):
                state = Production.begin_m3_bible_generation(project, document_id)
                started = True
            m3 = state["m3"]
            analyses = []
            for image_id, image in m3["images"].items():
                if not image.get("active"):
                    continue
                version = next(
                    (
                        item for item in image["analysis_versions"]
                        if item["id"] == image.get("current_analysis_id")
                    ),
                    None,
                )
                if not version:
                    raise ValueError("Thiếu kết quả phân tích của ảnh tham khảo.")
                analyses.append({
                    "reference_id": image_id,
                    "analysis": version["result"],
                })
            synthesis = next(
                (
                    item for item in m3["synthesis_versions"]
                    if item["id"] == m3.get("current_synthesis_id")
                ),
                None,
            )
            if not synthesis:
                raise ValueError("Thiếu kết quả tổng hợp ảnh tham khảo.")
            result = self._factory().generate_production_bible(document_id, {
                "project_setup": {
                    key: value
                    for key, value in state["inputs"].items()
                    if key != "reference_images"
                },
                "selected_concept": state.get("selected_concept") or {},
                "script_sections": state.get("script_sections") or [],
                "reference_analyses": analyses,
                "synthesis": synthesis["result"],
                "priorities": m3["priorities"],
                "existing_content": (m3["bibles"][document_id].get("current") or {}).get(
                    "content",
                    {},
                ),
            })
            with self._lock_for(project):
                return Production.save_m3_bible(
                    project,
                    document_id,
                    result.get("content"),
                    source="ai",
                    note="Gemini tạo hoặc tạo lại tài liệu",
                    usage=result.get("usage"),
                )
        except (ApiError, ValueError, httpx.HTTPError) as exc:
            if started:
                with self._lock_for(project):
                    Production.fail_m3_bible_generation(project, document_id, str(exc))
            raise
        finally:
            self._finish_m3_operation(project, operation)

    def save_production_bible(
        self,
        folder: str,
        document_id: str,
        content: dict,
        note: str = "",
    ) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.save_m3_bible(
                project,
                document_id,
                content,
                source="manual",
                note=note,
            )

    def regenerate_production_bible_item(
        self,
        folder: str,
        document_id: str,
        item_id: str,
    ) -> dict:
        project = self._production_project_path(folder)
        if document_id not in {"characters", "environments"}:
            raise ValueError("Chỉ có thể tạo lại từng Character hoặc Environment.")
        operation = f"m3:bible:{document_id}:item:{item_id}"
        self._begin_m3_operation(project, operation)
        try:
            with self._lock_for(project):
                state = Production.m3_bible_generation_context(project)
            document = state["m3"]["bibles"][document_id]
            content = (document.get("current") or {}).get("content") or {}
            item = next(
                (
                    value for value in content.get("items", [])
                    if value.get("id") == item_id
                ),
                None,
            )
            if item is None:
                raise ValueError("Không tìm thấy mục cần tạo lại.")
            reference_analyses = []
            for image_id, image in state["m3"]["images"].items():
                if not image.get("active"):
                    continue
                version = next(
                    (
                        value for value in image["analysis_versions"]
                        if value["id"] == image.get("current_analysis_id")
                    ),
                    None,
                )
                if not version:
                    raise ValueError("Thiếu kết quả phân tích của ảnh tham khảo.")
                reference_analyses.append({
                    "reference_id": image_id,
                    "analysis": version["result"],
                })
            response = self._factory().regenerate_production_bible_item(document_id, {
                "project_setup": {
                    key: value
                    for key, value in state["inputs"].items()
                    if key != "reference_images"
                },
                "selected_concept": state.get("selected_concept") or {},
                "script_sections": state.get("script_sections") or [],
                "reference_analyses": reference_analyses,
                "synthesis": next(
                    (
                        version["result"]
                        for version in state["m3"]["synthesis_versions"]
                        if version["id"] == state["m3"].get("current_synthesis_id")
                    ),
                    {},
                ),
                "priorities": state["m3"]["priorities"],
                "existing_content": content,
                "item": item,
            })
            return response
        finally:
            self._finish_m3_operation(project, operation)

    def submit_production_bibles_for_approval(self, folder: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.submit_m3_bibles_for_approval(project)

    def approve_production_bible(self, folder: str, document_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.approve_m3_bible(project, document_id)

    def restore_production_bible_version(
        self,
        folder: str,
        document_id: str,
        version_id: str,
    ) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return Production.restore_m3_bible_version(project, document_id, version_id)

    # --- M4 Scene & Shot Planning ---
    def generate_production_shot_plan(self, folder: str, mode: str = "replace") -> dict:
        project = self._production_project_path(folder)
        self._begin_m3_operation(project, "m4:plan")
        try:
            context = ProductionStages.shot_planning_context(project)
            payload = {
                "project_setup": context["inputs"],
                "selected_concept": context["selected_concept"],
                "script_sections": context["script_sections"],
                "bibles": context["bibles"],
            }
            with self._lock_for(project):
                ProductionStages.begin_shot_planning(project)
            try:
                result = self._factory().generate_production_shot_plan(payload)
            except (ApiError, ValueError, httpx.HTTPError) as exc:
                with self._lock_for(project):
                    ProductionStages.fail_shot_planning(project, str(exc))
                raise
            with self._lock_for(project):
                return ProductionStages.record_shot_plan(
                    project, result.get("scenes") or [], mode,
                )
        finally:
            self._finish_m3_operation(project, "m4:plan")

    def regenerate_production_shot(self, folder: str, scene_id: str, shot_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            state = Production.snapshot(project)
            scene = next(
                (s for s in state["m4"]["scenes"] if s["id"] == scene_id), None,
            )
            shot = next(
                (sh for sh in (scene or {}).get("shots", []) if sh["id"] == shot_id),
                None,
            )
            if scene is None or shot is None:
                raise ValueError("Không tìm thấy Shot cần tạo lại.")
            context = ProductionStages.shot_planning_context(project)
        payload = {
            "project_setup": context["inputs"],
            "selected_concept": context["selected_concept"],
            "script_sections": context["script_sections"],
            "bibles": context["bibles"],
            "scene": {"title": scene.get("title"), "summary": scene.get("summary")},
            "shot": shot,
            "instruction": "",
        }
        result = self._factory().regenerate_production_shot(payload)
        with self._lock_for(project):
            return ProductionStages.update_shot(
                project, shot_id, result, note="AI tạo lại Shot",
            )

    def add_production_scene(self, folder: str, title: str = "") -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.add_scene(project, title)

    def update_production_scene(self, folder: str, scene_id: str, patch: dict) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.update_scene(project, scene_id, patch)

    def delete_production_scene(self, folder: str, scene_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.delete_scene(project, scene_id)

    def move_production_scene(self, folder: str, scene_id: str, target_index: int) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.move_scene(project, scene_id, target_index)

    def duplicate_production_scene(self, folder: str, scene_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.duplicate_scene(project, scene_id)

    def add_production_shot(self, folder: str, scene_id: str, after_shot_id: str | None = None) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.add_shot(project, scene_id, after_shot_id)

    def update_production_shot(self, folder: str, shot_id: str, patch: dict) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.update_shot(project, shot_id, patch)

    def delete_production_shot(self, folder: str, shot_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.delete_shot(project, shot_id)

    def move_production_shot(self, folder: str, shot_id: str, target_scene_id: str, target_index: int) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.move_shot(project, shot_id, target_scene_id, target_index)

    def duplicate_production_shot(self, folder: str, shot_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.duplicate_shot(project, shot_id)

    def restore_production_shot_version(self, folder: str, shot_id: str, version_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.restore_shot_version(project, shot_id, version_id)

    # --- M5 Storyboard ---
    def set_storyboard_image_settings(self, folder: str, settings: dict) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.set_storyboard_image_settings(project, settings)

    def select_storyboard_version(self, folder: str, shot_id: str, version_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.select_storyboard_version(project, shot_id, version_id)

    def import_storyboard_image(self, folder: str, shot_id: str) -> dict:
        project = self._production_project_path(folder)
        if not self._window:
            raise RuntimeError("Cửa sổ ứng dụng chưa sẵn sàng.")
        selected = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            file_types=("Ảnh (*.png;*.jpg;*.jpeg;*.webp)",),
        )
        if not selected:
            return Production.snapshot(project)
        source = Path(selected[0]).resolve(strict=True)
        destination_dir = project / "assets" / "storyboard"
        destination_dir.mkdir(parents=True, exist_ok=True)
        destination = destination_dir / f"{uuid.uuid4().hex}_{source.name}"
        shutil.copy2(source, destination)
        with self._lock_for(project):
            return ProductionStages.record_storyboard_version(
                project,
                shot_id,
                destination.relative_to(project).as_posix(),
                prompt="",
                source="upload",
            )

    def use_storyboard_as_start(self, folder: str, shot_id: str, version_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.begin_storyboard_reuse_as_start(project, shot_id, version_id)

    def generate_storyboard_image(self, folder: str, shot_id: str) -> dict:
        project = self._production_project_path(folder)
        key = (str(project), "storyboard")
        with self._active_lock:
            if key in self._active_runs:
                raise ValueError("Đang tạo ảnh storyboard.")
            self._active_runs.add(key)
        try:
            context = ProductionStages.storyboard_context(project, shot_id)
            with self._lock_for(project):
                ProductionStages.begin_storyboard_generation(project, shot_id)
            settings = S.load()
            api = Factory(settings["serverUrl"], settings["clientKey"])
            if not api.health().get("ready"):
                raise ApiError("Máy chủ chưa sẵn sàng.")
            parts: list[tuple[str, Path]] = []
            for index, relative in enumerate(context["references"]):
                parts.append((f"ref{index + 1}", project / relative))
            config = {
                "videoMode": "image_to_video",
                "taskType": "storyboard_image",
                "prompt": context["prompt"],
                "settings": context["settings"],
            }
            run_id = api.create_run(config, parts)
            state = api.wait(run_id, lambda message: None)
            if state.get("status") != "success":
                raise ApiError(state.get("step") or "Tạo ảnh storyboard thất bại.")
            destination_dir = project / "assets" / "storyboard"
            destination_dir.mkdir(parents=True, exist_ok=True)
            destination = destination_dir / f"{shot_id[:8]}_{run_id}.png"
            api.download(run_id, "storyboard_image", destination)
            with self._lock_for(project):
                return ProductionStages.record_storyboard_version(
                    project,
                    shot_id,
                    destination.relative_to(project).as_posix(),
                    metadata={"run_id": run_id, "settings": context["settings"]},
                    prompt=context["prompt"],
                )
        except Exception as exc:
            with self._lock_for(project):
                if Production.load(project) is not None:
                    ProductionStages.fail_storyboard_generation(project, shot_id, str(exc))
            raise
        finally:
            with self._active_lock:
                self._active_runs.discard(key)

    # --- M6 Asset Preparation ---
    def update_production_asset(self, folder: str, shot_id: str, patch: dict) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.update_asset(project, shot_id, patch)

    def import_production_asset_image(self, folder: str, shot_id: str, kind: str) -> dict:
        project = self._production_project_path(folder)
        if kind not in {"start_frame", "end_frame", "character_refs", "environment_refs"}:
            raise ValueError("Loại asset không hợp lệ.")
        if not self._window:
            raise RuntimeError("Cửa sổ ứng dụng chưa sẵn sàng.")
        selected = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=kind in {"character_refs", "environment_refs"},
            file_types=("Ảnh (*.png;*.jpg;*.jpeg;*.webp)",),
        )
        if not selected:
            return Production.snapshot(project)
        destination_dir = project / "assets" / "preparation"
        destination_dir.mkdir(parents=True, exist_ok=True)
        imported = []
        for selected_path in selected:
            source = Path(selected_path).resolve(strict=True)
            destination = destination_dir / f"{uuid.uuid4().hex}_{source.name}"
            shutil.copy2(source, destination)
            imported.append({
                "id": uuid.uuid4().hex,
                "path": destination.relative_to(project).as_posix(),
            })
        with self._lock_for(project):
            if kind in {"start_frame", "end_frame"}:
                patch = {kind: {"source": "upload", **imported[0]}}
            else:
                current = ProductionStages.asset_context(project, shot_id)["asset"].get(kind, [])
                patch = {kind: current + imported}
            return ProductionStages.update_asset(project, shot_id, patch)

    # --- M7 Video Generation ---
    def set_video_generation_settings(
        self,
        folder: str,
        concurrency: int | None = None,
        model: str | None = None,
        settings: dict | None = None,
    ) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.set_video_generation_settings(
                project, concurrency=concurrency, model=model, settings=settings,
            )

    def generate_production_videos(
        self,
        folder: str,
        shot_ids: list[str] | None = None,
    ) -> dict:
        project = self._production_project_path(folder)
        state = Production.snapshot(project)
        if state["stage_status"].get("asset_preparation") != "approved":
            raise ValueError("Duyệt Asset Preparation trước khi tạo video.")
        # Trước tiên thử lấy lại kết quả các run đã gửi đi (tránh tạo trùng).
        try:
            self.sync_production_videos(folder)
        except (ApiError, httpx.HTTPError):
            pass
        state = Production.snapshot(project)
        selected = shot_ids or [shot["id"] for shot in ProductionStages.all_shots(state)]
        selected = [
            shot_id for shot_id in selected
            if (state["m7"]["shots"].get(shot_id) or {}).get("status") != "success"
        ]
        for shot_id in selected:
            ProductionStages.prepare_video_job(project, shot_id)
        concurrency = max(1, min(8, int(state["m7"].get("concurrency") or 2)))
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = [
                pool.submit(self._generate_one_video, project, shot_id)
                for shot_id in selected
            ]
            for future in futures:
                future.result()
        return Production.snapshot(project)

    def _generate_one_video(self, project: Path, shot_id: str) -> None:
        key = (str(project), shot_id)
        with self._active_lock:
            if key in self._active_runs:
                return
            self._active_runs.add(key)
        try:
            job = ProductionStages.video_job_payload(project, shot_id)
            settings = S.load()
            api = Factory(settings["serverUrl"], settings["clientKey"])
            if not api.health().get("ready"):
                raise ApiError("Máy chủ chưa sẵn sàng.")
            with self._lock_for(project):
                ProductionStages.mark_video_submitted(
                    project, shot_id, "processing", job_idempotency=job["idempotency"],
                )
            parts: list[tuple[str, Path]] = []
            if job.get("start_path"):
                parts.append(("s1_start", project / job["start_path"]))
            if job.get("end_path"):
                parts.append(("s1_end", project / job["end_path"]))
            config = {
                "videoMode": job["video_mode"],
                "model": job["model"],
                "duration": job["duration_seconds"],
                "aspectRatio": job["aspectRatio"],
                "resolution": job["resolution"],
                "shots": [{
                    "videoPrompt": job["prompt"],
                    "model": job["model"],
                }],
            }
            run_id = api.create_run(config, parts)
            with self._lock_for(project):
                ProductionStages.mark_video_submitted(
                    project, shot_id, "running", run_id=run_id,
                )
            state = api.wait(
                run_id,
                lambda message: self._append_log(project, None, message),
            )
            status = state.get("status")
            if status == "success":
                destination_dir = project / "assets" / "videos"
                destination_dir.mkdir(parents=True, exist_ok=True)
                destination = destination_dir / f"{shot_id[:8]}_{run_id}.mp4"
                api.download(run_id, "shot1_video", destination)
                with self._lock_for(project):
                    ProductionStages.record_video_success(
                        project,
                        shot_id,
                        destination.relative_to(project).as_posix(),
                        run_id=run_id,
                        provider_job_id=str(state.get("providerJobId") or ""),
                    )
            else:
                with self._lock_for(project):
                    ProductionStages.record_video_failure(
                        project, shot_id, state.get("step") or status or "failed",
                    )
        except Exception as exc:
            with self._lock_for(project):
                if Production.load(project) is not None:
                    ProductionStages.record_video_failure(project, shot_id, str(exc))
            raise
        finally:
            with self._active_lock:
                self._active_runs.discard(key)

    def cancel_production_video(self, folder: str, shot_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.cancel_video(project, shot_id)

    def sync_production_videos(self, folder: str) -> dict:
        """Đồng bộ lại các run đã gửi: tải video nếu provider đã tạo xong."""
        project = self._production_project_path(folder)
        pending = ProductionStages.pending_video_runs(project)
        api = self._factory()
        synced = 0
        still_running: list[str] = []
        failed: list[dict[str, str]] = []
        for item in pending:
            shot_id = item["shot_id"]
            run_id = item["run_id"]
            try:
                state = api.get_run(run_id)
            except (ApiError, httpx.HTTPError) as exc:
                failed.append({"shot_id": shot_id, "reason": str(exc)})
                continue
            status = state.get("status")
            if status != "success":
                if status in {"failed", "needs_edit"}:
                    with self._lock_for(project):
                        ProductionStages.record_video_failure(
                            project, shot_id, state.get("step") or status or "failed",
                        )
                    failed.append({"shot_id": shot_id, "reason": status or "failed"})
                else:
                    still_running.append(shot_id)
                continue
            file_name = "shot1_video"
            if file_name not in (state.get("files") or {}):
                failed.append({"shot_id": shot_id, "reason": "Run chưa lưu video."})
                continue
            destination_dir = project / "assets" / "videos"
            destination_dir.mkdir(parents=True, exist_ok=True)
            destination = destination_dir / f"{shot_id[:8]}_{run_id}.mp4"
            api.download(run_id, file_name, destination)
            with self._lock_for(project):
                ProductionStages.record_video_success(
                    project,
                    shot_id,
                    destination.relative_to(project).as_posix(),
                    run_id=run_id,
                )
            synced += 1
        return {
            "production": Production.snapshot(project),
            "synced": synced,
            "still_running": still_running,
            "failed": failed,
        }

    # --- M8 Voice & Audio ---
    def list_voice_options(self) -> dict:
        return self._factory().list_voices()

    def save_voice_settings(self, folder: str, patch: dict) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.voice_settings(project, patch)

    def prepare_voice_segments(self, folder: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.prepare_voice_segments(project)

    def generate_voice_segment(self, folder: str, segment_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            payload = ProductionStages.voice_segment_payload(project, segment_id)
        api = self._factory()
        try:
            audio, metadata = api.synthesize_voice({
                "text": payload["text"],
                "voice_id": payload["voice_id"],
                "model_id": payload["model_id"] or None,
                "settings": payload["settings"],
            })
        except Exception as exc:
            with self._lock_for(project):
                ProductionStages.fail_voice_segment(project, segment_id, str(exc))
            raise
        destination_dir = project / "assets" / "voice"
        destination_dir.mkdir(parents=True, exist_ok=True)
        destination = destination_dir / f"{segment_id[:8]}_{uuid.uuid4().hex[:8]}.mp3"
        destination.write_bytes(audio)
        with self._lock_for(project):
            return ProductionStages.record_voice_segment(
                project,
                segment_id,
                destination.relative_to(project).as_posix(),
                metadata=metadata,
            )

    def import_audio_asset(self, folder: str, kind: str) -> dict:
        project = self._production_project_path(folder)
        if kind not in {"music", "sfx"}:
            raise ValueError("Loại asset âm thanh không hợp lệ.")
        if not self._window:
            raise RuntimeError("Cửa sổ ứng dụng chưa sẵn sàng.")
        selected = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            file_types=("Âm thanh (*.mp3;*.wav;*.m4a;*.ogg)",),
        )
        if not selected:
            return Production.snapshot(project)
        source = Path(selected[0]).resolve(strict=True)
        destination_dir = project / "assets" / "audio"
        destination_dir.mkdir(parents=True, exist_ok=True)
        destination = destination_dir / f"{uuid.uuid4().hex}_{source.name}"
        shutil.copy2(source, destination)
        with self._lock_for(project):
            return ProductionStages.add_music_asset(
                project, kind, destination.relative_to(project).as_posix(),
            )

    def remove_audio_asset(self, folder: str, kind: str, asset_id: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.remove_music_asset(project, kind, asset_id)

    # --- M9 Subtitle & Timeline ---
    def build_production_timeline(self, folder: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.build_timeline(project)

    def generate_production_subtitles(self, folder: str, source: str = "script") -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.generate_subtitles(project, source)

    def update_production_subtitles(
        self,
        folder: str,
        subtitles: list | None = None,
        srt: str | None = None,
    ) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.update_subtitles(project, subtitles=subtitles, srt=srt)

    # --- M10 Export & CapCut ---
    def export_production_bundle(self, folder: str, output_name: str = "") -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            plan = ProductionStages.export_plan(project, output_name)
            state = Production.load(project)
            assets: list[dict[str, str]] = []
            seen = set()
            for track in plan["timeline"].get("tracks", []):
                for item in track.get("items", []):
                    path = item.get("path")
                    if not path or path in seen:
                        continue
                    seen.add(path)
                    assets.append({
                        "path": path,
                        "name": Path(path).name,
                        "kind": "video" if track.get("kind") == "video" else "audio",
                    })
            result = ProductionStages.write_export(
                project,
                plan["destination"],
                plan["timeline"],
                plan["subtitles"],
                assets,
            )
            return ProductionStages.record_export(project, result)

    def verify_production_export(self, folder: str, destination: str) -> dict:
        project = self._production_project_path(folder)
        with self._lock_for(project):
            return ProductionStages.verify_export(project, destination)

    def generate_ideas(self, payload: dict) -> dict:
        self._require_ai_project()
        return self._factory().generate_ideas(payload)

    def generate_storyboard(self, payload: dict) -> dict:
        self._require_ai_project()
        return self._factory().generate_storyboard(payload)

    def export_storyboard(
        self,
        title: str,
        storyboard: dict,
        settings: dict,
    ) -> dict:
        project = self._require_ai_project()
        shot_count = len(storyboard.get("shots") or [])
        if not 1 <= shot_count <= P.MAX_SHOTS:
            raise ValueError(f"Số shot phải từ 1 đến {P.MAX_SHOTS}.")
        try:
            duration = int(settings["duration_seconds"])
            aspect = str(settings["aspect_ratio"])
            if duration not in {5, 10} or aspect not in {"16:9", "9:16", "1:1"}:
                raise ValueError("Thời lượng hoặc tỉ lệ khung hình không hợp lệ.")
            output = P.create(
                f"{title} - sản xuất",
                "transition_video",
                shot_count,
            )
            job = video_job_from_storyboard(
                storyboard,
                output,
                duration,
                aspect,
                str(settings.get("video_model") or "2.6"),
            )
            save_job(job, output)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(str(exc)) from exc
        self.project_dir = output
        return self.get_snapshot()

    def _validate(
        self,
        project: Path,
        job: Job,
        shot_indexes: list[int] | None = None,
    ) -> None:
        workflow = P.workflow(project)
        if workflow in P.VIDEO_WORKFLOWS and job.video_mode not in VIDEO_MODES:
            raise ValueError("Chế độ tạo video không hợp lệ.")
        if self.catalog_loaded and not self._rules_for(workflow, job, job.model):
            raise ValueError("Không có mức giá hỗ trợ model và chế độ video này trong catalog.")
        indexes = shot_indexes if shot_indexes is not None else list(range(len(job.shots)))
        for index in indexes:
            shot = job.shots[index]
            if not shot.video_prompt.strip():
                raise ValueError(f"Video {index + 1}: nhập prompt video.")
            if workflow not in P.VIDEO_WORKFLOWS:
                continue
            mode = job.video_mode
            if mode != "text_to_video" and not shot.start.paths:
                raise ValueError(f"Video {index + 1}: chọn ảnh tham chiếu đầu.")
            if mode in {"start_end_to_video", "edit_start_end_to_video"} and not shot.end.paths:
                raise ValueError(f"Video {index + 1}: chọn ảnh tham chiếu cuối.")
            if mode == "edit_start_end_to_video":
                if not shot.start.prompt.strip():
                    raise ValueError(f"Video {index + 1}: nhập prompt chỉnh ảnh đầu.")
                if not shot.end.prompt.strip():
                    raise ValueError(f"Video {index + 1}: nhập prompt chỉnh ảnh cuối.")

    def _rules_for(self, workflow: str, job: Job, model: str) -> list[dict]:
        return [
            rule
            for rule in (self.catalog.get("rules") or [])
            if str(rule.get("model")) == model
            and self._rule_supports(workflow, job.video_mode, rule)
        ]

    @staticmethod
    def _rule_supports(workflow: str, video_mode: str, rule: dict) -> bool:
        operation = str(rule.get("operation") or "")
        if rule.get("audio") or rule.get("motionControl"):
            return False
        if workflow == "transition_video":
            return operation in {"image-to-video", "omni-reference"}
        if workflow not in P.VIDEO_WORKFLOWS:
            return True
        if video_mode == "text_to_video":
            return (
                operation == "text-to-video" or bool(rule.get("textToVideo"))
            ) and not bool(rule.get("tailImage"))
        if operation not in {"image-to-video", "omni-reference", ""}:
            return False
        if video_mode in {"start_end_to_video", "edit_start_end_to_video"}:
            return bool(rule.get("tailImage"))
        return not bool(rule.get("tailImage"))

    def _factory(self) -> Factory:
        settings = S.load()
        if not settings.get("clientKey") or not settings.get("serverUrl"):
            raise ValueError("Hãy cấu hình URL server và key client trước.")
        return Factory(settings["serverUrl"], settings["clientKey"])

    def _require_project(self) -> Path:
        if not self.project_dir or not self.project_dir.is_dir():
            raise ValueError("Hãy mở một dự án trước.")
        return self.project_dir

    def _require_ai_project(self) -> Path:
        project = self._require_project()
        if P.workflow(project) != "ai_video":
            raise ValueError("Hãy mở dự án trợ lý AI.")
        return project

    def _production_project_path(self, folder: str) -> Path:
        project = self._project_path(folder)
        if P.workflow(project) != "youtube_production":
            raise ValueError("Hãy mở một project AI YouTube Production.")
        return project

    def _production_reference_metadata(
        self,
        project: Path,
        reference: dict,
    ) -> dict:
        try:
            image_path = (project / reference["path"]).resolve(strict=True)
        except OSError as exc:
            raise ValueError(f"Không tìm thấy ảnh tham khảo: {reference['name']}") from exc
        if (
            not image_path.is_relative_to(project.resolve())
            or not image_path.is_file()
            or image_path.suffix.lower() not in _PRODUCTION_IMAGE_SUFFIXES
        ):
            raise ValueError(f"Ảnh tham khảo không hợp lệ: {reference['name']}")
        try:
            with Image.open(image_path) as image:
                image_format = (image.format or "").upper()
                width, height = image.size
                image.verify()
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
            raise ValueError(f"Không thể đọc ảnh tham khảo {reference['name']}: {exc}") from exc
        if width <= 0 or height <= 0 or width * height > _PRODUCTION_IMAGE_MAX_PIXELS:
            raise ValueError(
                f"Ảnh tham khảo {reference['name']} vượt giới hạn 40 megapixel."
            )
        mime_type = {
            "JPEG": "image/jpeg",
            "PNG": "image/png",
            "WEBP": "image/webp",
            "BMP": "image/bmp",
        }.get(image_format)
        if not mime_type:
            raise ValueError(f"Định dạng ảnh {reference['name']} không được hỗ trợ.")
        stat = image_path.stat()
        return {
            "id": reference["id"],
            "name": reference["name"],
            "path": reference["path"],
            "mime_type": mime_type,
            "size_bytes": stat.st_size,
            "width": width,
            "height": height,
            "modified_ns": stat.st_mtime_ns,
        }

    def _production_reference_image(
        self,
        project: Path,
        reference: dict,
    ) -> tuple[str, bytes, str]:
        metadata = self._production_reference_metadata(project, reference)
        try:
            image_path = (project / reference["path"]).resolve(strict=True)
        except OSError as exc:
            raise ValueError(f"Không tìm thấy ảnh tham khảo: {reference['name']}") from exc
        if metadata["size_bytes"] > 50 * 1024 * 1024:
            raise ValueError(
                f"Ảnh {reference['name']} vượt giới hạn 50 MiB trước khi chuyển đổi."
            )
        try:
            with Image.open(image_path) as image:
                image.load()
                if image.format == "BMP":
                    if image.mode not in {"RGB", "L"}:
                        image = image.convert("RGB")
                    output = io.BytesIO()
                    image.save(output, format="JPEG", quality=90, optimize=True)
                    image_data = output.getvalue()
                    mime_type = "image/jpeg"
                else:
                    image_data = image_path.read_bytes()
                    mime_type = metadata["mime_type"]
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
            raise ValueError(f"Không thể chuẩn bị ảnh {reference['name']}: {exc}") from exc
        if len(image_data) > _PRODUCTION_IMAGE_MAX_BYTES:
            raise ValueError(
                f"Ảnh {reference['name']} vượt giới hạn gửi 10 MiB."
            )
        fingerprint = hashlib.sha256(image_data).hexdigest()
        return mime_type, image_data, fingerprint

    def _project_path(self, folder: str) -> Path:
        base = P.root().resolve()
        project = Path(folder).resolve()
        if not project.is_relative_to(base):
            raise ValueError("Đường dẫn dự án không hợp lệ.")
        return project

    def _lock_for(self, project: Path) -> threading.RLock:
        key = str(project)
        with self._active_lock:
            return self._project_locks.setdefault(key, threading.RLock())

    def _begin_production_operation(self, project: Path, operation: str) -> dict:
        key = (str(project), operation)
        with self._active_lock:
            if key in self._active_production_ops:
                raise ValueError("Đang có một tác vụ production chạy cho project này.")
            self._active_production_ops.add(key)
        started = False
        try:
            with self._lock_for(project):
                if operation == "concepts":
                    state = Production.begin_concept_generation(project)
                elif operation == "script":
                    state = Production.begin_script_generation(project)
                else:
                    raise ValueError("Loại tác vụ production không hợp lệ.")
                started = True
                return state
        finally:
            if not started:
                self._finish_production_operation(project, operation)

    def _begin_m3_operation(self, project: Path, operation: str) -> None:
        key = (str(project), operation)
        with self._active_lock:
            if key in self._active_production_ops:
                raise ValueError("Đang có một tác vụ M3 chạy cho project này.")
            self._active_production_ops.add(key)

    def _finish_m3_operation(self, project: Path, operation: str) -> None:
        with self._active_lock:
            self._active_production_ops.discard((str(project), operation))

    def _finish_production_operation(self, project: Path, operation: str) -> None:
        with self._active_lock:
            self._active_production_ops.discard((str(project), operation))

    def _production_ops_for(self, project: Path) -> set[str]:
        with self._active_lock:
            return {
                operation
                for folder, operation in self._active_production_ops
                if folder == str(project)
            }

    def _active_runs_for_current(self) -> list[int | None]:
        if not self.project_dir:
            return []
        with self._active_lock:
            return [
                index for folder, index in self._active_runs
                if folder == str(self.project_dir)
            ]
