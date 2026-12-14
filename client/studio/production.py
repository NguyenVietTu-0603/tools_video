from __future__ import annotations

import hashlib
import json
import re
import uuid
from copy import deepcopy
from datetime import datetime
from math import ceil
from pathlib import Path
from typing import Any

from studio import production_stages

PRODUCTION_FILE = "production.json"
SCHEMA_VERSION = 1
STAGES = (
    "setup",
    "concept",
    "script",
    "reference_analysis",
    "visual_bible",
    "scene_shot_planning",
    "storyboard",
    "asset_preparation",
    "video_generation",
    "voice_audio",
    "subtitle_timeline",
    "export",
)
STAGE_STATUSES = {
    "not_started",
    "processing",
    "waiting_approval",
    "approved",
    "failed",
    "needs_revision",
}
_INPUT_FIELDS = {
    "topic",
    "script_description",
    "language",
    "target_audience",
    "platform",
    "target_duration",
    "aspect_ratio",
    "storytelling_style",
    "tone",
    "additional_requirements",
    "reference_images",
}
_IMAGE_SUFFIXES = {".bmp", ".jpeg", ".jpg", ".png", ".webp"}
_M3_DOCUMENTS = ("characters", "environments", "visual_style")
_M3_PRIORITIES = ("character", "environment", "visual_style")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _path(folder: Path) -> Path:
    return Path(folder) / PRODUCTION_FILE


def create(folder: Path, project_id: str, project_name: str) -> dict[str, Any]:
    now = _now()
    state: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "project_id": project_id,
        "project_name": project_name,
        "created_at": now,
        "updated_at": now,
        "current_stage": "setup",
        "overall_status": "draft",
        "stage_status": {stage: "not_started" for stage in STAGES},
        "m2_status": "setup",
        "concept_runs": [],
        "selected_concept_id": None,
        "script": {
            "current_version_id": None,
            "target_duration": "",
        },
        "script_versions": [],
        "m3": _new_m3_state(),
        "inputs": {
            "topic": "",
            "script_description": "",
            "language": "",
            "target_audience": "",
            "platform": "YouTube",
            "target_duration": "",
            "aspect_ratio": "16:9",
            "storytelling_style": "",
            "tone": "",
            "additional_requirements": "",
            "reference_images": [],
        },
        "m4": production_stages.new_m4_state(),
        "m5": production_stages.new_m5_state(),
        "m6": production_stages.new_m6_state(),
        "m7": production_stages.new_m7_state(),
        "m8": production_stages.new_m8_state(),
        "m9": production_stages.new_m9_state(),
        "m10": production_stages.new_m10_state(),
    }
    _write(folder, state)
    return state


def load(folder: Path) -> dict[str, Any] | None:
    path = _path(folder)
    if not path.is_file():
        return None
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Không đọc được dữ liệu production: {exc}") from exc
    if not isinstance(state, dict) or state.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Dữ liệu production không đúng phiên bản schema được hỗ trợ.")
    if state.get("current_stage") not in STAGES:
        raise ValueError("Giai đoạn hiện tại của production không hợp lệ.")
    statuses = state.get("stage_status")
    if not isinstance(statuses, dict) or any(
        statuses.get(stage) not in STAGE_STATUSES for stage in STAGES
    ):
        raise ValueError("Trạng thái các giai đoạn production không hợp lệ.")
    if not isinstance(state.get("inputs"), dict):
        raise ValueError("Thông tin Project Setup không hợp lệ.")
    _ensure_m2_state(state)
    _ensure_m3_state(state)
    from studio import production_stages

    production_stages.ensure_states(state)
    return state


def save_inputs(folder: Path, inputs: dict[str, Any]) -> dict[str, Any]:
    state = load(folder)
    if state is None:
        raise ValueError("Không tìm thấy dữ liệu production của project.")
    if not isinstance(inputs, dict):
        raise ValueError("Thông tin project không hợp lệ.")
    normalized = _normalize_inputs(folder, inputs)
    if normalized == state.get("inputs"):
        return state
    references_changed = (
        normalized.get("reference_images") != state["inputs"].get("reference_images", [])
    )
    other_inputs_changed = any(
        normalized.get(field) != state["inputs"].get(field)
        for field in _INPUT_FIELDS - {"reference_images"}
    )

    if normalized["target_duration"] != state["inputs"].get("target_duration", ""):
        state["script"]["target_duration"] = normalized["target_duration"]
    state["inputs"] = normalized
    if references_changed:
        _sync_m3_reference_ids(state)
    if other_inputs_changed:
        _invalidate_m3(state, "project_setup_changed")
    if not other_inputs_changed:
        state["updated_at"] = _now()
        _write(folder, state)
        return snapshot(folder)

    if state["stage_status"].get("setup") == "approved":
        state["current_stage"] = "setup"
        state["stage_status"]["setup"] = "needs_revision"
        for stage in STAGES[1:]:
            if state["stage_status"].get(stage) != "not_started":
                state["stage_status"][stage] = "needs_revision"
        state["overall_status"] = "needs_revision"
        state["m2_status"] = "concept_generation"
        state["selected_concept_id"] = None
    else:
        state["stage_status"]["setup"] = "waiting_approval"
    state["updated_at"] = _now()
    _write(folder, state)
    return state


def approve_stage(folder: Path, stage_id: str) -> dict[str, Any]:
    state = load(folder)
    if state is None:
        raise ValueError("Không tìm thấy dữ liệu production của project.")
    if stage_id not in STAGES or stage_id != state["current_stage"]:
        raise ValueError("Chỉ có thể duyệt giai đoạn hiện tại.")
    if stage_id != "setup":
        from studio import production_stages

        return production_stages.approve_stage(folder, stage_id)
    if len(str(state["inputs"].get("topic") or "").strip()) < 3:
        raise ValueError("Nhập chủ đề có ít nhất 3 ký tự trước khi duyệt.")

    state["stage_status"][stage_id] = "approved"
    next_stage = STAGES[STAGES.index(stage_id) + 1]
    state["current_stage"] = next_stage
    state["m2_status"] = "concept_generation"
    state["overall_status"] = "draft"
    state["updated_at"] = _now()
    _write(folder, state)
    return state


def snapshot(folder: Path) -> dict[str, Any]:
    state = load(folder)
    if state is None:
        raise ValueError("Không tìm thấy dữ liệu production của project.")
    sections = _current_script_sections(state)
    target_duration = state["script"].get("target_duration") or state["inputs"].get("target_duration", "")
    summary = estimate_script(
        sections,
        state["inputs"].get("language", ""),
        target_duration,
        state["inputs"].get("storytelling_style", ""),
    )
    from studio import production_stages

    return {
        **state,
        "m3": _m3_snapshot(state["m3"]),
        "m4_summary": production_stages.m4_summary(state),
        "selected_concept": _find_concept(state, state.get("selected_concept_id")),
        "current_inputs_hash": _inputs_hash(state["inputs"]),
        "script_sections": sections,
        "script_summary": summary,
    }


def recover_interrupted_operations(
    folder: Path,
    active_operations: set[str] | None = None,
) -> dict[str, Any]:
    state = _require_state(folder)
    active = active_operations or set()
    recovered = False
    if (
        state["stage_status"].get("concept") == "processing"
        and "concepts" not in active
    ):
        state["stage_status"]["concept"] = "failed"
        state["m2_status"] = "concept_generation"
        recovered = True
    if state["stage_status"].get("script") == "processing" and "script" not in active:
        state["stage_status"]["script"] = "failed"
        state["m2_status"] = "script_generation"
        recovered = True
    m3 = state["m3"]
    if m3.get("status") == "analyzing" and not any(
        operation in {"m3:analysis", "m3:synthesis"}
        or operation.startswith("m3:analysis:")
        for operation in active
    ):
        for image in m3.get("images", {}).values():
            if image.get("status") == "analyzing":
                image["status"] = "failed"
                image["error"] = "Phân tích bị gián đoạn; có thể thử lại."
        m3["status"] = "failed"
        state["stage_status"]["reference_analysis"] = "failed"
        recovered = True
    if m3.get("synthesis_status") == "processing" and "m3:synthesis" not in active:
        m3["synthesis_status"] = "failed"
        m3["status"] = "failed"
        state["stage_status"]["reference_analysis"] = "failed"
        recovered = True
    for document_id, document in m3.get("bibles", {}).items():
        if (
            document.get("status") == "processing"
            and f"m3:bible:{document_id}" not in active
        ):
            document["status"] = "failed"
            m3["status"] = "failed"
            state["stage_status"]["visual_bible"] = "failed"
            recovered = True
    if recovered:
        state["updated_at"] = _now()
        _write(folder, state)
    return snapshot(folder)


def begin_concept_generation(folder: Path) -> dict[str, Any]:
    state = _require_state(folder)
    if state["stage_status"].get("setup") != "approved":
        raise ValueError("Duyệt Project Setup trước khi tạo concept.")
    if state["current_stage"] not in {"concept", "script"}:
        raise ValueError("Concept chỉ có thể phát triển sau khi duyệt Project Setup.")
    if state["stage_status"].get("concept") == "processing":
        raise ValueError("Đang có một lượt tạo concept chạy cho project này.")
    if len(str(state["inputs"].get("topic") or "").strip()) < 3:
        raise ValueError("Nhập chủ đề có ít nhất 3 ký tự trước khi tạo concept.")
    state["m2_status"] = "concept_generation" if not state.get("selected_concept_id") else state["m2_status"]
    if not state.get("selected_concept_id"):
        state["stage_status"]["concept"] = "processing"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def record_concepts(folder: Path, concepts: list[dict[str, Any]]) -> dict[str, Any]:
    state = _require_state(folder)
    if (
        not state.get("selected_concept_id")
        and state["stage_status"].get("concept") != "processing"
    ):
        raise ValueError("Không có lượt tạo concept đang chờ kết quả.")
    normalized = _normalize_concepts(concepts)
    run_id = uuid.uuid4().hex
    for index, concept in enumerate(normalized, start=1):
        concept["id"] = f"{run_id}_{index}"
    state["concept_runs"].append({
        "id": run_id,
        "created_at": _now(),
        "source_inputs_hash": _inputs_hash(state["inputs"]),
        "concepts": normalized,
    })
    if state.get("selected_concept_id"):
        state["stage_status"]["concept"] = "approved"
    else:
        state["stage_status"]["concept"] = "waiting_approval"
        state["m2_status"] = "waiting_concept_selection"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def fail_concept_generation(folder: Path) -> dict[str, Any]:
    state = _require_state(folder)
    if not state.get("selected_concept_id"):
        state["stage_status"]["concept"] = "failed"
        state["m2_status"] = "concept_generation"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def select_concept(folder: Path, concept_id: str) -> dict[str, Any]:
    state = _require_state(folder)
    if state["stage_status"].get("setup") != "approved":
        raise ValueError("Duyệt Project Setup trước khi chọn concept.")
    concept = _find_concept(state, concept_id)
    if concept is None:
        raise ValueError("Concept đã chọn không tồn tại.")
    if not _concept_is_current(state, concept_id):
        raise ValueError("Project Setup đã thay đổi. Hãy tạo concept mới trước khi chọn.")
    if state.get("selected_concept_id") == concept_id:
        return snapshot(folder)
    state["selected_concept_id"] = concept_id
    _invalidate_m3(state, "selected_concept_changed")
    state["stage_status"]["concept"] = "approved"
    state["current_stage"] = "script"
    state["m2_status"] = "script_generation"
    if _current_script_sections(state):
        state["stage_status"]["script"] = "needs_revision"
    elif state["stage_status"].get("script") == "processing":
        state["stage_status"]["script"] = "not_started"
    state["overall_status"] = "draft"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def begin_script_generation(folder: Path) -> dict[str, Any]:
    state = _require_state(folder)
    if state["stage_status"].get("setup") != "approved":
        raise ValueError("Duyệt Project Setup trước khi tạo kịch bản.")
    if not state.get("selected_concept_id") or not _find_concept(
        state, state["selected_concept_id"],
    ):
        raise ValueError("Chọn concept trước khi tạo kịch bản.")
    if not _concept_is_current(state, state["selected_concept_id"]):
        raise ValueError("Project Setup đã thay đổi. Hãy chọn concept mới trước khi tạo kịch bản.")
    if state["stage_status"].get("script") == "processing":
        raise ValueError("Đang có một lượt tạo kịch bản chạy cho project này.")
    state["current_stage"] = "script"
    state["m2_status"] = "script_generation"
    state["stage_status"]["script"] = "processing"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def record_script_generation(folder: Path, sections: list[dict[str, Any]]) -> dict[str, Any]:
    state = _require_state(folder)
    if state["stage_status"].get("script") != "processing":
        raise ValueError("Không có lượt tạo kịch bản đang chờ kết quả.")
    normalized = _normalize_script_sections(
        sections,
        state["inputs"].get("language", ""),
        state["inputs"].get("storytelling_style", ""),
    )
    _validate_script_structure(normalized)
    existing = _current_script_sections(state)
    version = _append_script_version(
        state,
        existing,
        normalized,
        source="ai",
        note="Tạo kịch bản bằng Gemini",
        concept_id=state.get("selected_concept_id"),
    )
    state["script"]["current_version_id"] = version["id"]
    _invalidate_m3(state, "script_generation_changed")
    state["script"].setdefault(
        "target_duration",
        state["inputs"].get("target_duration", ""),
    )
    state["stage_status"]["script"] = "waiting_approval"
    state["m2_status"] = "editing"
    state["current_stage"] = "script"
    state["overall_status"] = "draft"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def fail_script_generation(folder: Path) -> dict[str, Any]:
    state = _require_state(folder)
    state["stage_status"]["script"] = "failed"
    state["m2_status"] = "script_generation"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def save_script(
    folder: Path,
    sections: list[dict[str, Any]],
    source: str = "manual",
    note: str = "",
) -> dict[str, Any]:
    state = _require_state(folder)
    if not state.get("selected_concept_id"):
        raise ValueError("Chọn concept trước khi chỉnh sửa kịch bản.")
    if source not in {"ai", "manual"}:
        raise ValueError("Nguồn phiên bản kịch bản không hợp lệ.")
    normalized = _normalize_script_sections(
        sections,
        state["inputs"].get("language", ""),
        state["inputs"].get("storytelling_style", ""),
        allow_empty=True,
    )
    current = _current_script_sections(state)
    if normalized == current:
        return snapshot(folder)
    version = _append_script_version(
        state,
        current,
        normalized,
        source=source,
        note=note.strip() or ("Chỉnh sửa bằng AI" if source == "ai" else "Chỉnh sửa thủ công"),
        concept_id=state.get("selected_concept_id"),
    )
    state["script"]["current_version_id"] = version["id"]
    _invalidate_m3(state, "script_changed")
    state["stage_status"]["script"] = (
        "needs_revision"
        if state["stage_status"].get("script") == "approved"
        else "waiting_approval"
    )
    state["m2_status"] = "editing"
    state["current_stage"] = "script"
    state["overall_status"] = "needs_revision" if version.get("was_approved") else "draft"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def set_script_target_duration(folder: Path, target_duration: str) -> dict[str, Any]:
    state = _require_state(folder)
    if not isinstance(target_duration, str):
        raise ValueError("Thời lượng mục tiêu phải là chuỗi.")
    target_duration = target_duration.strip()
    if len(target_duration) > 100:
        raise ValueError("Thời lượng mục tiêu quá dài.")
    if target_duration != state["script"].get("target_duration", ""):
        state["script"]["target_duration"] = target_duration
        state["updated_at"] = _now()
        _write(folder, state)
    return snapshot(folder)


def submit_script_for_approval(folder: Path) -> dict[str, Any]:
    state = _require_state(folder)
    _validate_approvable_script(state)
    if state["stage_status"].get("script") == "approved":
        raise ValueError("Kịch bản này đã được duyệt.")
    state["m2_status"] = "waiting_script_approval"
    state["stage_status"]["script"] = "waiting_approval"
    state["current_stage"] = "script"
    state["overall_status"] = "waiting_approval"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def approve_script(folder: Path) -> dict[str, Any]:
    state = _require_state(folder)
    _validate_approvable_script(state)
    if state["m2_status"] != "waiting_script_approval":
        raise ValueError("Gửi kịch bản đi duyệt trước khi xác nhận duyệt.")
    state["m2_status"] = "approved"
    state["stage_status"]["script"] = "approved"
    state["current_stage"] = "script"
    state["overall_status"] = "approved"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def script_version(folder: Path, version_id: str) -> dict[str, Any]:
    state = _require_state(folder)
    return {
        "version": _version_metadata(_find_version(state, version_id)),
        "sections": _script_at_version(state, version_id),
    }


def compare_script_versions(
    folder: Path,
    left_version_id: str,
    right_version_id: str,
) -> dict[str, Any]:
    state = _require_state(folder)
    return {
        "left": script_version(folder, left_version_id),
        "right": script_version(folder, right_version_id),
    }


def restore_script_version(folder: Path, version_id: str) -> dict[str, Any]:
    state = _require_state(folder)
    version = _find_version(state, version_id)
    target = _script_at_version(state, version_id)
    current = _current_script_sections(state)
    if current == target:
        return snapshot(folder)
    concept_id = version.get("concept_id")
    if concept_id and _concept_is_current(state, concept_id):
        state["selected_concept_id"] = concept_id
        state["stage_status"]["concept"] = "approved"
    restored = _append_script_version(
        state,
        current,
        target,
        source="manual",
        note=f"Khôi phục phiên bản {version.get('number', '?')}",
        concept_id=state.get("selected_concept_id"),
    )
    state["script"]["current_version_id"] = restored["id"]
    _invalidate_m3(state, "script_version_restored")
    state["stage_status"]["script"] = "waiting_approval"
    if state.get("selected_concept_id") and _concept_is_current(
        state,
        state["selected_concept_id"],
    ):
        state["m2_status"] = "editing"
        state["current_stage"] = "script"
    else:
        state["selected_concept_id"] = None
        state["m2_status"] = "waiting_concept_selection"
        state["stage_status"]["concept"] = "waiting_approval"
        state["current_stage"] = "concept"
    state["overall_status"] = "needs_revision" if state["overall_status"] == "approved" else "draft"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def sync_m3_references(
    folder: Path,
    metadata: list[dict[str, Any]],
) -> dict[str, Any]:
    state = _require_state(folder)
    _sync_m3_references(state, metadata)
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def begin_reference_analysis(folder: Path, reference_id: str) -> dict[str, Any]:
    state = _require_state(folder)
    _require_m3_prerequisites(state)
    image = _m3_image(state, reference_id)
    _invalidate_m3_synthesis_and_bibles(state, "reference_analysis_started")
    image["status"] = "analyzing"
    image["error"] = None
    state["m3"]["status"] = "analyzing"
    state["stage_status"]["reference_analysis"] = "processing"
    state["current_stage"] = "reference_analysis"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def cached_reference_analysis(
    folder: Path,
    reference_id: str,
    fingerprint: str,
) -> dict[str, Any] | None:
    state = _require_state(folder)
    image = _m3_image(state, reference_id)
    version_id = image.get("current_analysis_id")
    version = _m3_version(image.get("analysis_versions", []), version_id)
    if (
        image.get("status") == "analysis_completed"
        and not image.get("stale")
        and version
        and version.get("source_fingerprint") == fingerprint
    ):
        return deepcopy(version)
    return None


def record_reference_analysis(
    folder: Path,
    reference_id: str,
    fingerprint: str,
    result: dict[str, Any],
    usage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    state = _require_state(folder)
    image = _m3_image(state, reference_id)
    if image.get("status") != "analyzing":
        raise ValueError("Không có lượt phân tích ảnh tham khảo đang chờ kết quả.")
    if not isinstance(result, dict):
        raise ValueError("Kết quả phân tích ảnh không hợp lệ.")
    version = {
        "id": uuid.uuid4().hex,
        "number": len(image["analysis_versions"]) + 1,
        "created_at": _now(),
        "source_fingerprint": fingerprint,
        "result": deepcopy(result),
        "usage": _safe_usage(usage),
    }
    image["analysis_versions"].append(version)
    image["current_analysis_id"] = version["id"]
    image["status"] = "analysis_completed"
    image["stale"] = False
    image["error"] = None
    _invalidate_m3_synthesis_and_bibles(state, "reference_analysis_changed")
    all_analyzed = _all_active_references_analyzed(state)
    state["m3"]["status"] = "analysis_completed" if all_analyzed else "waiting_for_analysis"
    state["stage_status"]["reference_analysis"] = (
        "waiting_approval" if all_analyzed else "not_started"
    )
    if all_analyzed:
        state["current_stage"] = "reference_analysis"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def fail_reference_analysis(
    folder: Path,
    reference_id: str,
    error: str,
) -> dict[str, Any]:
    state = _require_state(folder)
    image = _m3_image(state, reference_id)
    image["status"] = "failed"
    image["error"] = str(error)[:500]
    state["m3"]["status"] = "failed"
    state["stage_status"]["reference_analysis"] = "failed"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def begin_reference_synthesis(folder: Path) -> dict[str, Any]:
    state = _require_state(folder)
    _require_m3_prerequisites(state)
    if not _all_active_references_analyzed(state):
        raise ValueError("Phân tích tất cả ảnh tham khảo trước khi tổng hợp.")
    _invalidate_m3_bibles(state, "reference_synthesis_started")
    state["m3"]["current_synthesis_id"] = None
    state["m3"]["approved_synthesis_id"] = None
    state["m3"]["synthesis_status"] = "processing"
    state["m3"]["status"] = "analyzing"
    state["stage_status"]["reference_analysis"] = "processing"
    state["current_stage"] = "reference_analysis"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def record_reference_synthesis(
    folder: Path,
    result: dict[str, Any],
    priorities: dict[str, list[str]],
    usage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    state = _require_state(folder)
    if state["m3"].get("synthesis_status") != "processing":
        raise ValueError("Không có lượt tổng hợp ảnh tham khảo đang chờ kết quả.")
    normalized_priorities = _normalize_m3_priorities(state, priorities)
    version = {
        "id": uuid.uuid4().hex,
        "number": len(state["m3"]["synthesis_versions"]) + 1,
        "created_at": _now(),
        "priorities": normalized_priorities,
        "source_analysis_ids": {
            image_id: image["current_analysis_id"]
            for image_id, image in state["m3"]["images"].items()
            if image.get("active")
        },
        "result": deepcopy(result),
        "usage": _safe_usage(usage),
    }
    state["m3"]["synthesis_versions"].append(version)
    state["m3"]["current_synthesis_id"] = version["id"]
    state["m3"]["priorities"] = normalized_priorities
    state["m3"]["approved_synthesis_id"] = None
    state["m3"]["synthesis_status"] = "analysis_completed"
    state["stage_status"]["reference_analysis"] = "waiting_approval"
    state["current_stage"] = "reference_analysis"
    _invalidate_m3_bibles(state, "reference_synthesis_changed")
    state["m3"]["status"] = "analysis_completed"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def fail_reference_synthesis(folder: Path, error: str) -> dict[str, Any]:
    state = _require_state(folder)
    state["m3"]["synthesis_status"] = "failed"
    state["m3"]["status"] = "failed"
    state["m3"]["error"] = str(error)[:500]
    state["stage_status"]["reference_analysis"] = "failed"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def set_reference_priorities(
    folder: Path,
    priorities: dict[str, list[str]],
) -> dict[str, Any]:
    state = _require_state(folder)
    normalized = _normalize_m3_priorities(state, priorities)
    if normalized != state["m3"].get("priorities"):
        state["m3"]["priorities"] = normalized
        state["m3"]["current_synthesis_id"] = None
        state["m3"]["approved_synthesis_id"] = None
        state["m3"]["synthesis_status"] = "not_started"
        _invalidate_m3_bibles(state, "reference_priorities_changed")
        if _all_active_references_analyzed(state):
            state["m3"]["status"] = "analysis_completed"
            state["stage_status"]["reference_analysis"] = "waiting_approval"
        state["updated_at"] = _now()
        _write(folder, state)
    return snapshot(folder)


def approve_reference_analysis(folder: Path) -> dict[str, Any]:
    state = _require_state(folder)
    m3 = state["m3"]
    current_synthesis = _m3_version(
        m3["synthesis_versions"],
        m3.get("current_synthesis_id"),
    )
    if (
        m3.get("status") != "analysis_completed"
        or not current_synthesis
        or not _all_active_references_analyzed(state)
        or current_synthesis.get("source_analysis_ids") != {
            image_id: image["current_analysis_id"]
            for image_id, image in m3["images"].items()
            if image.get("active")
        }
    ):
        raise ValueError("Hoàn tất phân tích và tổng hợp ảnh hiện tại trước khi duyệt.")
    m3["approved_synthesis_id"] = current_synthesis["id"]
    m3["status"] = "building_visual_bible"
    state["stage_status"]["reference_analysis"] = "approved"
    state["current_stage"] = "visual_bible"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def begin_m3_bible_generation(folder: Path, document_id: str) -> dict[str, Any]:
    state = _require_state(folder)
    _require_approved_m3_analysis(state)
    document = _m3_document(state, document_id)
    if document.get("status") == "processing":
        raise ValueError("Đang tạo tài liệu Visual Bible này.")
    document["status"] = "processing"
    document["error"] = None
    state["m3"]["status"] = "building_visual_bible"
    state["stage_status"]["visual_bible"] = "processing"
    state["current_stage"] = "visual_bible"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def m3_bible_generation_context(folder: Path) -> dict[str, Any]:
    state = _require_state(folder)
    _require_approved_m3_analysis(state)
    return snapshot(folder)


def fail_m3_bible_generation(
    folder: Path,
    document_id: str,
    error: str,
) -> dict[str, Any]:
    state = _require_state(folder)
    document = _m3_document(state, document_id)
    document["status"] = "failed"
    document["error"] = str(error)[:500]
    m3 = state["m3"]
    analysis_ok = (
        m3.get("approved_synthesis_id")
        and m3.get("approved_synthesis_id") == m3.get("current_synthesis_id")
        and _all_active_references_analyzed(state)
    )
    if analysis_ok:
        # Chỉ tài liệu này lỗi; vẫn cho phép tạo lại/tài liệu khác tiếp tục.
        m3["status"] = "building_visual_bible"
        state["stage_status"]["visual_bible"] = "needs_revision"
    else:
        m3["status"] = "failed"
        state["stage_status"]["visual_bible"] = "failed"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def save_m3_bible(
    folder: Path,
    document_id: str,
    content: dict[str, Any],
    source: str = "manual",
    note: str = "",
    usage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    state = _require_state(folder)
    _require_approved_m3_analysis(state)
    document = _m3_document(state, document_id)
    normalized = _normalize_m3_bible(state, document_id, content)
    current = _m3_version(document["versions"], document.get("current_version_id"))
    if current and current.get("content") == normalized:
        return snapshot(folder)
    version = {
        "id": uuid.uuid4().hex,
        "number": len(document["versions"]) + 1,
        "created_at": _now(),
        "source": source if source in {"ai", "manual", "restore"} else "manual",
        "note": str(note)[:500],
        "content": normalized,
        "usage": _safe_usage(usage),
    }
    document["versions"].append(version)
    document["current_version_id"] = version["id"]
    document["approved_version_id"] = None
    document["status"] = "waiting_approval"
    document["error"] = None
    state["m3"]["status"] = "editing"
    state["stage_status"]["visual_bible"] = "waiting_approval"
    state["current_stage"] = "visual_bible"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def submit_m3_bibles_for_approval(folder: Path) -> dict[str, Any]:
    state = _require_state(folder)
    _require_approved_m3_analysis(state)
    for document_id in _M3_DOCUMENTS:
        document = _m3_document(state, document_id)
        current = _m3_version(document["versions"], document.get("current_version_id"))
        if not current:
            raise ValueError(f"Tạo và lưu tài liệu {document_id} trước khi gửi duyệt.")
        _validate_m3_bible_for_approval(document_id, current["content"])
        document["status"] = "waiting_approval"
    state["m3"]["status"] = "waiting_for_approval"
    state["stage_status"]["visual_bible"] = "waiting_approval"
    state["current_stage"] = "visual_bible"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def approve_m3_bible(folder: Path, document_id: str) -> dict[str, Any]:
    state = _require_state(folder)
    document = _m3_document(state, document_id)
    current = _m3_version(document["versions"], document.get("current_version_id"))
    if document.get("status") != "waiting_approval" or not current:
        raise ValueError("Gửi tài liệu Visual Bible đi duyệt trước khi xác nhận.")
    _validate_m3_bible_for_approval(document_id, current["content"])
    document["approved_version_id"] = current["id"]
    document["status"] = "approved"
    if all(
        state["m3"]["bibles"][key]["status"] == "approved"
        for key in _M3_DOCUMENTS
    ):
        state["m3"]["status"] = "approved"
        state["stage_status"]["visual_bible"] = "approved"
        state["overall_status"] = "approved"
    else:
        state["m3"]["status"] = "waiting_for_approval"
        state["stage_status"]["visual_bible"] = "waiting_approval"
    state["current_stage"] = "visual_bible"
    state["updated_at"] = _now()
    _write(folder, state)
    return snapshot(folder)


def restore_m3_bible_version(
    folder: Path,
    document_id: str,
    version_id: str,
) -> dict[str, Any]:
    state = _require_state(folder)
    document = _m3_document(state, document_id)
    version = _m3_version(document["versions"], version_id)
    if not version:
        raise ValueError("Không tìm thấy phiên bản Visual Bible.")
    return save_m3_bible(
        folder,
        document_id,
        version["content"],
        source="restore",
        note=f"Khôi phục phiên bản {version['number']}",
    )


def _new_m3_state() -> dict[str, Any]:
    return {
        "status": "waiting_for_analysis",
        "images": {},
        "priorities": {key: [] for key in _M3_PRIORITIES},
        "synthesis_status": "not_started",
        "synthesis_versions": [],
        "current_synthesis_id": None,
        "approved_synthesis_id": None,
        "bibles": {
            key: {
                "status": "not_started",
                "versions": [],
                "current_version_id": None,
                "approved_version_id": None,
            }
            for key in _M3_DOCUMENTS
        },
    }


def _ensure_m3_state(state: dict[str, Any]) -> None:
    state.setdefault("m3", _new_m3_state())
    m3 = state["m3"]
    if not isinstance(m3, dict):
        raise ValueError("Dữ liệu M3 không hợp lệ.")
    defaults = _new_m3_state()
    for key, value in defaults.items():
        if key not in m3:
            m3[key] = value
    if not isinstance(m3.get("images"), dict) or not isinstance(m3.get("bibles"), dict):
        raise ValueError("Dữ liệu ảnh tham khảo hoặc Visual Bible không hợp lệ.")
    for document_id in _M3_DOCUMENTS:
        document = m3["bibles"].setdefault(document_id, defaults["bibles"][document_id])
        if not isinstance(document, dict) or not isinstance(document.get("versions"), list):
            raise ValueError("Lịch sử Visual Bible không hợp lệ.")


def _m3_snapshot(m3: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(m3)
    for document in result["bibles"].values():
        document["current"] = _m3_version(
            document["versions"],
            document.get("current_version_id"),
        )
    return result


def _sync_m3_references(
    state: dict[str, Any],
    metadata: list[dict[str, Any]],
) -> None:
    if not isinstance(metadata, list):
        raise ValueError("Metadata ảnh tham khảo không hợp lệ.")
    expected = {item["id"] for item in state["inputs"].get("reference_images", [])}
    received: dict[str, dict[str, Any]] = {}
    for item in metadata:
        if not isinstance(item, dict):
            raise ValueError("Metadata ảnh tham khảo không hợp lệ.")
        image_id = str(item.get("id") or "")
        if image_id not in expected or image_id in received:
            raise ValueError("Ảnh tham khảo không thuộc danh sách project hiện tại.")
        received[image_id] = {
            key: item.get(key)
            for key in ("name", "path", "mime_type", "size_bytes", "width", "height", "modified_ns")
        }
    if set(received) != expected:
        raise ValueError("Thiếu metadata của một hoặc nhiều ảnh tham khảo.")

    changed = False
    images = state["m3"]["images"]
    for image_id, image in images.items():
        active = image_id in expected
        if image.get("active") != active:
            image["active"] = active
            image["status"] = "inactive" if not active else "needs_revision"
            changed = True
    for image_id, image_metadata in received.items():
        image = images.get(image_id)
        if image is None:
            images[image_id] = {
                "id": image_id,
                "active": True,
                "metadata": image_metadata,
                "status": "waiting_for_analysis",
                "stale": True,
                "analysis_versions": [],
                "current_analysis_id": None,
                "error": None,
            }
            changed = True
            continue
        old_metadata = image.get("metadata") or {}
        changed_file = any(
            old_metadata.get(field) != image_metadata.get(field)
            for field in ("path", "size_bytes", "modified_ns")
        )
        if changed_file and image.get("current_analysis_id"):
            image["stale"] = True
            image["status"] = "needs_revision"
            changed = True
        if image.get("metadata") != image_metadata or not image.get("active"):
            image["metadata"] = image_metadata
            image["active"] = True
            changed = True
    if changed:
        kept = {image_id for image_id, image in images.items() if image.get("active")}
        for key, values in (state["m3"].get("priorities") or {}).items():
            state["m3"]["priorities"][key] = [
                image_id for image_id in values if image_id in kept
            ]
        _invalidate_m3(state, "reference_library_changed")


def _sync_m3_reference_ids(state: dict[str, Any]) -> None:
    references = {
        item["id"]: item for item in state["inputs"].get("reference_images", [])
    }
    images = state["m3"]["images"]
    changed = False
    for image_id, image in images.items():
        active = image_id in references
        if image.get("active") != active:
            image["active"] = active
            image["status"] = "needs_revision" if active else "inactive"
            changed = True
    for image_id, reference in references.items():
        if image_id not in images:
            images[image_id] = {
                "id": image_id,
                "active": True,
                "metadata": {
                    "name": reference["name"],
                    "path": reference["path"],
                },
                "status": "waiting_for_analysis",
                "stale": True,
                "analysis_versions": [],
                "current_analysis_id": None,
                "error": None,
            }
            changed = True
    if changed:
        _invalidate_m3(state, "reference_library_changed")


def _invalidate_m3(state: dict[str, Any], reason: str) -> None:
    m3 = state["m3"]
    has_history = bool(
        m3.get("synthesis_versions")
        or any(image.get("analysis_versions") for image in m3.get("images", {}).values())
        or any(doc.get("versions") for doc in m3.get("bibles", {}).values())
    )
    m3["approved_synthesis_id"] = None
    m3["current_synthesis_id"] = None
    m3["synthesis_status"] = "not_started"
    if has_history:
        m3["status"] = "needs_revision"
        if state["stage_status"].get("reference_analysis") != "not_started":
            state["stage_status"]["reference_analysis"] = "needs_revision"
        _invalidate_m3_bibles(state, reason)
    else:
        m3["status"] = "waiting_for_analysis"
        state["stage_status"]["reference_analysis"] = "not_started"


def _invalidate_m3_synthesis_and_bibles(state: dict[str, Any], reason: str) -> None:
    m3 = state["m3"]
    m3["current_synthesis_id"] = None
    m3["approved_synthesis_id"] = None
    m3["synthesis_status"] = "not_started"
    _invalidate_m3_bibles(state, reason)


def _invalidate_m3_bibles(state: dict[str, Any], reason: str) -> None:
    for document in state["m3"]["bibles"].values():
        if document.get("versions"):
            document["approved_version_id"] = None
            document["status"] = "needs_revision"
    if any(doc.get("versions") for doc in state["m3"]["bibles"].values()):
        state["m3"]["status"] = "needs_revision"
        if state["stage_status"].get("visual_bible") != "not_started":
            state["stage_status"]["visual_bible"] = "needs_revision"


def _m3_image(state: dict[str, Any], image_id: str) -> dict[str, Any]:
    image = state["m3"]["images"].get(image_id)
    if not image or not image.get("active"):
        raise ValueError("Không tìm thấy ảnh tham khảo đang hoạt động.")
    return image


def _all_active_references_analyzed(state: dict[str, Any]) -> bool:
    active = [
        image for image in state["m3"]["images"].values()
        if image.get("active")
    ]
    return bool(active) and all(
        image.get("status") == "analysis_completed"
        and not image.get("stale")
        and image.get("current_analysis_id")
        for image in active
    )


def _require_m3_prerequisites(state: dict[str, Any]) -> None:
    if state["stage_status"].get("script") != "approved":
        raise ValueError("Duyệt kịch bản M2 trước khi bắt đầu M3.")
    if not state.get("selected_concept_id"):
        raise ValueError("Chọn concept trước khi bắt đầu M3.")
    if not any(item.get("active") for item in state["m3"]["images"].values()):
        raise ValueError("Thêm ít nhất một ảnh tham khảo vào project.")


def _require_approved_m3_analysis(state: dict[str, Any]) -> None:
    if (
        state["m3"].get("status") not in {
            "building_visual_bible",
            "editing",
            "waiting_for_approval",
            "approved",
        }
        or not state["m3"].get("approved_synthesis_id")
        or state["m3"].get("approved_synthesis_id") != state["m3"].get("current_synthesis_id")
        or not _all_active_references_analyzed(state)
    ):
        raise ValueError("Duyệt kết quả phân tích và tổng hợp ảnh trước khi tạo Visual Bible.")


def _normalize_m3_priorities(
    state: dict[str, Any],
    priorities: dict[str, list[str]],
) -> dict[str, list[str]]:
    if not isinstance(priorities, dict):
        raise ValueError("Ưu tiên ảnh tham khảo không hợp lệ.")
    active_ids = {
        image_id for image_id, image in state["m3"]["images"].items()
        if image.get("active")
    }
    normalized = {}
    for key in _M3_PRIORITIES:
        values = priorities.get(key, [])
        if not isinstance(values, list) or any(not isinstance(image_id, str) for image_id in values):
            raise ValueError(f"Danh sách ảnh ưu tiên {key} không hợp lệ.")
        normalized[key] = list(dict.fromkeys(image_id for image_id in values if image_id in active_ids))
    return normalized


def _m3_document(state: dict[str, Any], document_id: str) -> dict[str, Any]:
    if document_id not in _M3_DOCUMENTS:
        raise ValueError("Loại Visual Bible không hợp lệ.")
    return state["m3"]["bibles"][document_id]


def _m3_version(versions: list[dict[str, Any]], version_id: str | None) -> dict[str, Any] | None:
    return next((version for version in versions if version.get("id") == version_id), None)


def _normalize_m3_bible(
    state: dict[str, Any],
    document_id: str,
    content: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(content, dict):
        raise ValueError("Nội dung Visual Bible không hợp lệ.")
    if document_id == "characters":
        items = content.get("items")
        if not isinstance(items, list) or len(items) > 100:
            raise ValueError("Danh sách Character Bible không hợp lệ.")
        normalized_items = [_normalize_m3_entity(item, "character") for item in items]
        _validate_unique_m3_entity_ids(normalized_items)
        _validate_m3_reference_ids(state, normalized_items)
        return {"items": normalized_items}
    if document_id == "environments":
        items = content.get("items")
        if not isinstance(items, list) or len(items) > 100:
            raise ValueError("Danh sách Environment Bible không hợp lệ.")
        normalized_items = [_normalize_m3_entity(item, "environment") for item in items]
        _validate_unique_m3_entity_ids(normalized_items)
        _validate_m3_reference_ids(state, normalized_items)
        return {"items": normalized_items}
    fields = (
        "overall_art_direction", "art_style", "lighting", "composition",
        "camera_language", "texture", "rendering_style", "character_rendering_rules",
        "environment_rendering_rules", "emotional_expression", "visual_storytelling",
        "negative_prompt", "master_visual_prompt",
    )
    normalized = {}
    for field in fields:
        value = content.get(field, "")
        if not isinstance(value, str):
            raise ValueError(f"Trường Visual Style không hợp lệ: {field}.")
        normalized[field] = value.strip()
    for field in ("color_palette", "consistency_rules"):
        value = content.get(field, [])
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            raise ValueError(f"Trường Visual Style không hợp lệ: {field}.")
        normalized[field] = [item.strip() for item in value]
    return normalized


def _normalize_m3_entity(item: dict[str, Any], kind: str) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise ValueError("Mục Visual Bible không hợp lệ.")
    fields = (
        ("name", "role", "appearance", "body_proportions", "face", "wardrobe",
         "recognition_features", "expressions", "art_style", "image_prompt", "negative_prompt")
        if kind == "character"
        else ("name", "description", "environment_type", "space", "architecture",
              "terrain", "lighting", "time_of_day", "visual_style", "environment_prompt")
    )
    normalized = {}
    for field in fields:
        value = item.get(field, "")
        if not isinstance(value, str):
            raise ValueError(f"Trường {kind} không hợp lệ: {field}.")
        normalized[field] = value.strip()
    normalized["id"] = str(item.get("id") or uuid.uuid4().hex)
    if not normalized["name"]:
        raise ValueError(f"Mục {kind} cần có tên.")
    list_fields = ("colors", "reference_image_ids") if kind == "character" else (
        "objects", "colors", "reference_image_ids",
    )
    for field in list_fields:
        value = item.get(field, [])
        if not isinstance(value, list) or any(not isinstance(entry, str) for entry in value):
            raise ValueError(f"Trường {kind} không hợp lệ: {field}.")
        normalized[field] = [entry.strip() for entry in value]
    approved = item.get("approved", False)
    if not isinstance(approved, bool):
        raise ValueError(f"Trường {kind} không hợp lệ: approved.")
    normalized["approved"] = approved
    return normalized


def _validate_unique_m3_entity_ids(items: list[dict[str, Any]]) -> None:
    ids = [item["id"] for item in items]
    if len(set(ids)) != len(ids):
        raise ValueError("ID trong Visual Bible không được trùng.")


def _validate_m3_reference_ids(
    state: dict[str, Any],
    items: list[dict[str, Any]],
) -> None:
    known_ids = set(state["m3"]["images"])
    if any(set(item["reference_image_ids"]) - known_ids for item in items):
        raise ValueError("Visual Bible tham chiếu ảnh không có trong project.")


def _validate_m3_bible_for_approval(
    document_id: str,
    content: dict[str, Any],
) -> None:
    if document_id in {"characters", "environments"}:
        if any(not item.get("approved") for item in content["items"]):
            raise ValueError(f"Duyệt từng mục trong tài liệu {document_id} trước.")
        required_fields = (
            ("appearance", "image_prompt")
            if document_id == "characters"
            else ("description", "environment_prompt")
        )
        if any(
            not all(str(item.get(field) or "").strip() for field in required_fields)
            for item in content["items"]
        ):
            raise ValueError(f"Hoàn thiện mô tả và prompt trong tài liệu {document_id} trước.")
    elif not content.get("master_visual_prompt", "").strip():
        raise ValueError("Master Visual Prompt không được để trống.")


def _safe_usage(usage: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(usage, dict):
        return {}
    return {
        key: value
        for key, value in usage.items()
        if key in {"prompt_token_count", "candidates_token_count", "total_token_count"}
        and isinstance(value, int)
        and value >= 0
    }


def _ensure_m2_state(state: dict[str, Any]) -> None:
    state.setdefault(
        "m2_status",
        "setup" if state.get("current_stage") == "setup" else "concept_generation",
    )
    state.setdefault("concept_runs", [])
    state.setdefault("selected_concept_id", None)
    state.setdefault("script", {
        "current_version_id": None,
        "target_duration": state.get("inputs", {}).get("target_duration", ""),
    })
    state.setdefault("script_versions", [])
    if not isinstance(state["concept_runs"], list):
        raise ValueError("Lịch sử concept không hợp lệ.")
    if not isinstance(state["script"], dict) or not isinstance(state["script_versions"], list):
        raise ValueError("Dữ liệu kịch bản không hợp lệ.")


def _require_state(folder: Path) -> dict[str, Any]:
    state = load(folder)
    if state is None:
        raise ValueError("Không tìm thấy dữ liệu production của project.")
    return state


def _normalize_concepts(concepts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(concepts, list) or not concepts:
        raise ValueError("Gemini không trả concept nào.")
    fields = (
        "title", "core_idea", "angle", "key_message", "viewer_appeal",
        "storytelling_style", "content_structure", "estimated_duration", "reason",
    )
    normalized = []
    for item in concepts:
        if not isinstance(item, dict):
            raise ValueError("Concept Gemini trả về không hợp lệ.")
        concept = {}
        for field in fields:
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Concept thiếu trường bắt buộc: {field}.")
            concept[field] = value.strip()
        normalized.append(concept)
    return normalized


def _find_concept(
    state: dict[str, Any],
    concept_id: str | None,
) -> dict[str, Any] | None:
    for run in state["concept_runs"]:
        for concept in run.get("concepts", []):
            if concept.get("id") == concept_id:
                return concept
    return None


def _concept_run(state: dict[str, Any], concept_id: str | None) -> dict[str, Any] | None:
    return next(
        (
            run for run in state["concept_runs"]
            if any(concept.get("id") == concept_id for concept in run.get("concepts", []))
        ),
        None,
    )


def _concept_is_current(state: dict[str, Any], concept_id: str | None) -> bool:
    run = _concept_run(state, concept_id)
    return bool(run and run.get("source_inputs_hash") == _inputs_hash(state["inputs"]))


def _inputs_hash(inputs: dict[str, Any]) -> str:
    source_inputs = {
        key: value for key, value in inputs.items()
        if key != "reference_images"
    }
    return hashlib.sha256(
        json.dumps(source_inputs, ensure_ascii=False, sort_keys=True).encode("utf-8"),
    ).hexdigest()


def _normalize_script_sections(
    sections: list[dict[str, Any]],
    language: str,
    storytelling_style: str,
    allow_empty: bool = False,
) -> list[dict[str, Any]]:
    if (
        not isinstance(sections, list)
        or (not sections and not allow_empty)
        or len(sections) > 40
    ):
        raise ValueError("Kịch bản cần có từ 1 đến 40 section.")
    normalized = []
    ids = set()
    for order, section in enumerate(sections):
        if not isinstance(section, dict):
            raise ValueError("Section kịch bản không hợp lệ.")
        section_id = str(section.get("id") or "").strip()
        title = str(section.get("title") or "").strip()
        kind = str(section.get("kind") or "supporting").strip().lower()
        narration = section.get("narration")
        if not section_id or section_id in ids or not title or not isinstance(narration, str):
            raise ValueError("Section thiếu ID, tiêu đề hoặc nội dung hợp lệ.")
        ids.add(section_id)
        narration = narration.strip()
        words = _count_words(narration)
        normalized.append({
            "id": section_id,
            "title": title,
            "kind": kind,
            "narration": narration,
            "objective": str(section.get("objective") or "").strip(),
            "word_count": words,
            "estimated_reading_seconds": _reading_seconds(
                narration,
                language,
                storytelling_style,
            ),
            "content_notes": str(section.get("content_notes") or "").strip(),
            "order": order,
        })
    return normalized


def _append_script_version(
    state: dict[str, Any],
    before: list[dict[str, Any]],
    after: list[dict[str, Any]],
    source: str,
    note: str,
    concept_id: str | None,
) -> dict[str, Any]:
    old_by_id = {section["id"]: section for section in before}
    new_by_id = {section["id"]: section for section in after}
    changes = []
    ordered_ids = list(dict.fromkeys(
        [section["id"] for section in before] + [section["id"] for section in after],
    ))
    for section_id in ordered_ids:
        old = old_by_id.get(section_id)
        new = new_by_id.get(section_id)
        if old != new:
            changes.append({
                "section_id": section_id,
                "before": old,
                "after": new,
            })
    version = {
        "id": uuid.uuid4().hex,
        "number": len(state["script_versions"]) + 1,
        "created_at": _now(),
        "source": source,
        "note": note,
        "concept_id": concept_id,
        "section_id": changes[0]["section_id"] if len(changes) == 1 else None,
        "section_ids": [change["section_id"] for change in changes],
        "changes": changes,
        "was_approved": state["stage_status"].get("script") == "approved",
    }
    state["script_versions"].append(version)
    return version


def _current_script_sections(state: dict[str, Any]) -> list[dict[str, Any]]:
    version_id = state["script"].get("current_version_id")
    if not version_id:
        return []
    return _script_at_version(state, version_id)


def _script_at_version(state: dict[str, Any], version_id: str) -> list[dict[str, Any]]:
    sections: dict[str, dict[str, Any]] = {}
    found = False
    for version in state["script_versions"]:
        for change in version.get("changes", []):
            after = change.get("after")
            section_id = change.get("section_id")
            if after is None:
                sections.pop(section_id, None)
            else:
                sections[section_id] = after
        if version.get("id") == version_id:
            found = True
            break
    if not found:
        raise ValueError("Không tìm thấy phiên bản kịch bản.")
    return sorted(sections.values(), key=lambda item: (item.get("order", 0), item["id"]))


def _find_version(state: dict[str, Any], version_id: str) -> dict[str, Any]:
    version = next(
        (item for item in state["script_versions"] if item.get("id") == version_id),
        None,
    )
    if version is None:
        raise ValueError("Không tìm thấy phiên bản kịch bản.")
    return version


def _version_metadata(version: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in version.items() if key != "changes"}


def _validate_approvable_script(state: dict[str, Any]) -> None:
    if not state.get("selected_concept_id") or not _find_concept(
        state, state["selected_concept_id"],
    ):
        raise ValueError("Chọn concept trước khi duyệt kịch bản.")
    if not _concept_is_current(state, state["selected_concept_id"]):
        raise ValueError("Project Setup đã thay đổi. Chọn concept mới trước khi duyệt kịch bản.")
    current_version_id = state["script"].get("current_version_id")
    current_version = _find_version(state, current_version_id) if current_version_id else None
    if not current_version or current_version.get("concept_id") != state["selected_concept_id"]:
        raise ValueError("Kịch bản chưa được tạo hoặc cập nhật theo concept đang chọn.")
    sections = _current_script_sections(state)
    if not sections or any(not section["narration"].strip() for section in sections):
        raise ValueError("Mọi section cần có lời dẫn trước khi duyệt kịch bản.")
    _validate_script_structure(sections)


def _validate_script_structure(sections: list[dict[str, Any]]) -> None:
    required = {
        "hook", "introduction", "main_content", "supporting", "climax", "conclusion",
    }
    kinds = {str(section.get("kind") or "").strip().lower() for section in sections}
    if len(sections) < 6 or not required.issubset(kinds):
        raise ValueError(
            "Kịch bản cần có Hook, Introduction, Main Content, Supporting Section, "
            "Climax và Conclusion."
        )


def estimate_script(
    sections: list[dict[str, Any]],
    language: str,
    target_duration: str = "",
    storytelling_style: str = "",
) -> dict[str, Any]:
    total_words = sum(_count_words(section.get("narration", "")) for section in sections)
    total_seconds = sum(
        _reading_seconds(section.get("narration", ""), language, storytelling_style)
        for section in sections
    )
    target_seconds = _target_seconds(target_duration)
    ratio = (total_seconds / target_seconds) if target_seconds else None
    recommendation = "unknown"
    if ratio is not None:
        recommendation = "too_long" if ratio > 1.15 else "too_short" if ratio < 0.85 else "close"
    return {
        "total_words": total_words,
        "estimated_seconds": total_seconds,
        "estimated_minutes": round(total_seconds / 60, 1),
        "target_seconds": target_seconds,
        "recommendation": recommendation,
        "is_estimate": True,
    }


def _count_words(text: str) -> int:
    return len(re.findall(r"\S+", text))


def _reading_seconds(text: str, language: str, storytelling_style: str) -> int:
    words = _count_words(text)
    if not words:
        return 0
    normalized_language = language.strip().lower()
    if any(token in normalized_language for token in ("中文", "chinese", "日本", "japanese", "한국", "korean")):
        units = len(re.sub(r"\s+", "", text))
        units_per_minute = 300
        content_seconds = units / units_per_minute * 60
    else:
        words_per_minute = 130 if any(
            token in normalized_language
            for token in ("vi", "vietnamese", "tiếng việt", "viet")
        ) else 145
        style = storytelling_style.lower()
        if any(token in style for token in ("slow", "dramatic", "chậm", "suy ngẫm")):
            words_per_minute *= 0.85
        elif any(token in style for token in ("fast", "quick", "nhanh")):
            words_per_minute *= 1.12
        content_seconds = words / words_per_minute * 60
    return ceil(content_seconds + 1.5)


def _target_seconds(value: str) -> int | None:
    text = value.strip().lower()
    if not text:
        return None
    clock = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", text)
    if clock:
        if clock.group(3) is not None:
            return int(clock.group(1)) * 3600 + int(clock.group(2)) * 60 + int(clock.group(3))
        return int(clock.group(1)) * 60 + int(clock.group(2))
    match = re.search(r"(\d+(?:[.,]\d+)?)", text)
    if not match:
        return None
    amount = float(match.group(1).replace(",", "."))
    if any(token in text for token in ("second", "sec", "giây")) or re.search(r"\d\s*s$", text):
        return round(amount)
    if any(token in text for token in ("hour", "giờ")) or re.search(r"\d\s*h$", text):
        return round(amount * 3600)
    return round(amount * 60)


def _normalize_inputs(folder: Path, inputs: dict[str, Any]) -> dict[str, Any]:
    unknown = set(inputs) - _INPUT_FIELDS
    if unknown:
        raise ValueError("Thông tin project chứa trường không được hỗ trợ.")
    normalized: dict[str, Any] = {}
    for field in _INPUT_FIELDS - {"reference_images"}:
        value = inputs.get(field, "")
        if not isinstance(value, str):
            raise ValueError(f"Trường {field} phải là chuỗi.")
        normalized[field] = value.strip()

    references = inputs.get("reference_images", [])
    if not isinstance(references, list):
        raise ValueError("Danh sách ảnh tham khảo không hợp lệ.")
    root = Path(folder).resolve()
    normalized_references = []
    seen = set()
    for reference in references:
        if not isinstance(reference, dict):
            raise ValueError("Ảnh tham khảo không hợp lệ.")
        name = str(reference.get("name") or "").strip()
        relative_path = str(reference.get("path") or "").strip()
        image_id = str(reference.get("id") or "").strip()
        if not name or not image_id or not relative_path:
            raise ValueError("Ảnh tham khảo thiếu thông tin.")
        try:
            path = (root / relative_path).resolve(strict=True)
        except OSError as exc:
            raise ValueError(f"Không tìm thấy ảnh tham khảo: {name}") from exc
        if not path.is_relative_to(root) or path.suffix.lower() not in _IMAGE_SUFFIXES:
            raise ValueError("Ảnh tham khảo không thuộc project hoặc sai định dạng.")
        canonical = path.relative_to(root).as_posix()
        if canonical in seen:
            continue
        if not path.is_file():
            raise ValueError(f"Không tìm thấy ảnh tham khảo: {name}")
        seen.add(canonical)
        normalized_references.append({
            "id": image_id,
            "name": name,
            "path": canonical,
        })
    normalized["reference_images"] = normalized_references
    return normalized


def _write(folder: Path, state: dict[str, Any]) -> None:
    path = _path(folder)
    temporary = path.with_suffix(".tmp")
    try:
        temporary.write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError as exc:
        raise ValueError(f"Không lưu được dữ liệu production: {exc}") from exc
