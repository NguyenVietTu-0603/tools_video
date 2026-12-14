from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from studio.job import DEFAULT_VIDEO_MODE, MAX_SHOTS, VIDEO_MODES, Job, load_job, save_job
from studio import production as Production


def root() -> Path:
    d = Path.home() / "Documents" / "StudioChuoiShot" / "projects"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _slug(name: str) -> str:
    s = re.sub(r"[^\w\-]+", "-", (name or "").strip(), flags=re.UNICODE)
    s = re.sub(r"-+", "-", s).strip("-") or "du-an"
    return s[:40]


def meta_path(folder: Path) -> Path:
    return folder / "project.json"


WORKFLOWS = {
    "single_video": "Video đơn",
    "transition_video": "Video chuyển cảnh",
    "image": "Tạo ảnh",
    "batch_video": "Video đơn song song",
    "ai_video": "Video qua trợ lý AI",
    "youtube_production": "AI YouTube Production",
}
SUPPORTED_WORKFLOWS = {
    "transition_video",
    "single_video",
    "batch_video",
    "ai_video",
    "youtube_production",
}
VIDEO_WORKFLOWS = {"single_video", "batch_video"}


def workflow(folder: Path) -> str:
    data = json.loads(meta_path(folder).read_text(encoding="utf-8"))
    return data.get("workflow") or "transition_video"


def create(
    name: str,
    workflow: str = "transition_video",
    shot_count: int = 1,
    video_mode: str = DEFAULT_VIDEO_MODE,
) -> Path:
    if workflow not in WORKFLOWS:
        raise ValueError("Workflow không hợp lệ")
    if workflow in VIDEO_WORKFLOWS and video_mode not in VIDEO_MODES:
        raise ValueError("Chế độ tạo video không hợp lệ")
    if workflow == "youtube_production":
        shot_count = 0
    elif workflow == "single_video":
        shot_count = 1
    elif not 1 <= int(shot_count) <= MAX_SHOTS:
        raise ValueError(f"Số shot phải từ 1 đến {MAX_SHOTS}")
    shot_count = int(shot_count)
    pid = uuid.uuid4().hex[:8]
    folder = root() / f"{_slug(name)}-{pid}"
    folder.mkdir(parents=True, exist_ok=True)
    meta = {
        "id": pid,
        "name": (name or "Dự án mới").strip() or "Dự án mới",
        "created": datetime.now().isoformat(timespec="seconds"),
        "status": "idle",
        "workflow": workflow,
        "shot_count": shot_count,
        "video_mode": video_mode,
    }
    meta_path(folder).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    if workflow == "youtube_production":
        Production.create(folder, pid, meta["name"])
    else:
        job = Job(shot_count=shot_count, output_dir=str(folder), video_mode=video_mode)
        save_job(job, folder)
    return folder


def list_projects() -> list[dict]:
    rows = []
    for d in sorted(root().iterdir(), reverse=True):
        if not d.is_dir() or not meta_path(d).is_file():
            continue
        try:
            m = json.loads(meta_path(d).read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if not m.get("workflow"):
            m["workflow"] = "transition_video"
            meta_path(d).write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
        m["folder"] = str(d)
        job = load_job(d)
        if job:
            m["status"] = job.status
            m["shot_count"] = job.shot_count
        rows.append(m)
    return rows


def delete(folder: Path) -> None:
    folder = Path(folder)
    base = str(root().resolve())
    target = str(folder.resolve())
    if folder.is_dir() and (target == base or target.startswith(base + os.sep)):
        shutil.rmtree(folder, ignore_errors=True)


def save_meta(folder: Path, **patch) -> None:
    p = meta_path(folder)
    data = {}
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {}
    if "workflow" in patch and patch["workflow"] != data.get("workflow", "transition_video"):
        raise ValueError("Workflow của dự án không thể thay đổi")
    data.update(patch)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def outputs(folder: Path) -> list[Path]:
    folder = Path(folder)
    files: list[Path] = []
    for pat in ("full.mp4", "*_video.mp4", "*_start.png", "*_end.png"):
        files.extend(sorted(folder.glob(pat)))
    seen = set()
    out = []
    for f in files:
        if f.name in seen or not f.is_file():
            continue
        seen.add(f.name)
        out.append(f)
    return out
