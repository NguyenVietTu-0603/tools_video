from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


MAX_SHOTS = 10
JOB_FILE = "job.json"
VIDEO_MODES = {
    "text_to_video": "Tạo video từ prompt",
    "image_to_video": "Tạo video từ ảnh tham chiếu và prompt",
    "start_end_to_video": "Tạo video từ ảnh đầu/cuối và prompt video",
    "edit_start_end_to_video": (
        "Tạo video từ ảnh đầu/cuối, prompt chỉnh riêng từng ảnh và prompt video"
    ),
}
DEFAULT_VIDEO_MODE = "text_to_video"


@dataclass
class FrameSpec:
    mode: str = "keep"  # keep | generate
    paths: list[str] = field(default_factory=list)
    prompt: str = ""


@dataclass
class ReferenceSuggestion:
    name: str = ""
    description: str = ""
    search_queries: list[str] = field(default_factory=list)


@dataclass
class Shot:
    end: FrameSpec = field(default_factory=FrameSpec)
    video_prompt: str = ""
    start: FrameSpec = field(default_factory=FrameSpec)
    reference_suggestions: list[ReferenceSuggestion] = field(default_factory=list)
    model: str = "2.6"
    run_id: str = ""
    status: str = "idle"


@dataclass
class Job:
    shot_count: int = 1
    shots: list[Shot] = field(default_factory=list)
    duration: str = "5s"
    aspect: str = "16:9"
    resolution: str = "Cao"
    model: str = "2.6"
    output_dir: str = ""
    status: str = "idle"
    current_step: str = ""
    log: list[str] = field(default_factory=list)
    run_id: str = ""
    video_mode: str = DEFAULT_VIDEO_MODE

    def __post_init__(self) -> None:
        self.ensure_shots()

    def ensure_shots(self) -> None:
        n = max(1, min(MAX_SHOTS, int(self.shot_count)))
        self.shot_count = n
        while len(self.shots) < n:
            self.shots.append(Shot())
        if len(self.shots) > n:
            self.shots = self.shots[:n]


def job_to_dict(job: Job) -> dict[str, Any]:
    return asdict(job)


def job_from_dict(data: dict[str, Any]) -> Job:
    shots = []
    for raw in data.get("shots") or []:
        start = FrameSpec(**raw.get("start") or {})
        end = FrameSpec(**raw.get("end") or {})
        reference_suggestions = []
        for item in raw.get("reference_suggestions") or []:
            if not isinstance(item, dict):
                continue
            queries = item.get("search_queries") or []
            if not isinstance(queries, list):
                queries = []
            reference_suggestions.append(
                ReferenceSuggestion(
                    name=str(item.get("name") or ""),
                    description=str(item.get("description") or ""),
                    search_queries=[str(query) for query in queries if query],
                )
            )
        shots.append(
            Shot(
                start=start,
                end=end,
                video_prompt=raw.get("video_prompt") or "",
                reference_suggestions=reference_suggestions,
                model=raw.get("model") or "2.6",
                run_id=raw.get("run_id") or "",
                status=raw.get("status") or "idle",
            )
        )
    job = Job(
        shot_count=int(data.get("shot_count") or 1),
        shots=shots,
        duration=data.get("duration") or "5s",
        aspect=data.get("aspect") or "16:9",
        resolution=data.get("resolution") or "Cao",
        model=data.get("model") or "2.6",
        output_dir=data.get("output_dir") or "",
        status=data.get("status") or "idle",
        current_step=data.get("current_step") or "",
        log=list(data.get("log") or []),
        run_id=data.get("run_id") or "",
        video_mode=data.get("video_mode") or DEFAULT_VIDEO_MODE,
    )
    return job


def save_job(job: Job, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / JOB_FILE
    path.write_text(json.dumps(job_to_dict(job), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_job(directory: Path) -> Job | None:
    path = directory / JOB_FILE
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return job_from_dict(data)
