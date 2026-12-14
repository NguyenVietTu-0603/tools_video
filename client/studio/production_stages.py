from __future__ import annotations

"""M4–M10 production stages.

The state lives in ``production.json`` and is owned by ``studio.production``.
This module only mutates stage-specific sub-trees; it never replaces the
M1–M3 data structures.  Every mutation creates a versioned entry so history
is never lost.
"""

import hashlib
import json
import re
import uuid
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

STAGE_ORDER = (
    "scene_shot_planning",
    "storyboard",
    "asset_preparation",
    "video_generation",
    "voice_audio",
    "subtitle_timeline",
    "export",
)

_SHOT_TEXT_FIELDS = (
    "title",
    "description",
    "action",
    "camera_angle",
    "camera_movement",
    "composition",
    "emotion",
    "image_prompt",
    "video_prompt",
)
_SHOT_LIST_FIELDS = ("character_ids", "environment_ids", "reference_ids")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


_APPROVERS: dict[str, Callable[[Path], dict[str, Any]]] = {}


def register_approver(stage: str, fn: Callable[[Path], dict[str, Any]]) -> None:
    _APPROVERS[stage] = fn


def _new_id() -> str:
    return uuid.uuid4().hex


def _sha(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


# ---------------------------------------------------------------------------
# Defaults / schema
# ---------------------------------------------------------------------------

def _new_stage(state_name: str) -> dict[str, Any]:
    return {
        "status": "not_started",
        "versions": [],
        "current_version_id": None,
        "approved_version_id": None,
        "error": None,
    }


def _new_shot_version(data: dict[str, Any], source: str, note: str = "") -> dict[str, Any]:
    return {
        "id": _new_id(),
        "created_at": _now(),
        "source": source,
        "note": note,
        "data": deepcopy(data),
    }


def new_m4_state() -> dict[str, Any]:
    state = _new_stage("m4")
    state.update({
        "scenes": [],
        "generation_status": "not_started",
        "last_generation_error": None,
        "approved_scenes_id": None,
        "scenes_versions": [],
    })
    return state


def new_m5_state() -> dict[str, Any]:
    state = _new_stage("m5")
    state.update({
        "shots": {},
        "image_model": "",
        "image_settings": {},
    })
    return state


def new_m6_state() -> dict[str, Any]:
    state = _new_stage("m6")
    state.update({"shots": {}})
    return state


def new_m7_state() -> dict[str, Any]:
    state = _new_stage("m7")
    state.update({
        "shots": {},
        "concurrency": 2,
        "model": "",
        "settings": {},
    })
    return state


def new_m8_state() -> dict[str, Any]:
    state = _new_stage("m8")
    state.update({
        "voice_id": "",
        "voice_name": "",
        "model_id": "",
        "settings": {"stability": 0.5, "similarity_boost": 0.75, "speed": 1.0},
        "segments": [],
        "music": [],
        "sfx": [],
    })
    return state


def new_m9_state() -> dict[str, Any]:
    state = _new_stage("m9")
    state.update({
        "timeline": {"tracks": [], "duration_seconds": 0},
        "subtitles": [],
        "subtitle_source": "script",
    })
    return state


def new_m10_state() -> dict[str, Any]:
    state = _new_stage("m10")
    state.update({"exports": [], "last_export": None})
    return state


_DEFAULTS: dict[str, Callable[[], dict[str, Any]]] = {
    "m4": new_m4_state,
    "m5": new_m5_state,
    "m6": new_m6_state,
    "m7": new_m7_state,
    "m8": new_m8_state,
    "m9": new_m9_state,
    "m10": new_m10_state,
}


def ensure_states(state: dict[str, Any]) -> None:
    for key, factory in _DEFAULTS.items():
        existing = state.get(key)
        if not isinstance(existing, dict):
            state[key] = factory()
            continue
        defaults = factory()
        for field, value in defaults.items():
            existing.setdefault(field, deepcopy(value))


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _state(folder: Path) -> dict[str, Any]:
    from studio import production

    return production._require_state(folder)


def _save(folder: Path, state: dict[str, Any]) -> dict[str, Any]:
    from studio import production

    state["updated_at"] = production._now()
    production._write(folder, state)
    return production.snapshot(folder)


def _stage(state: dict[str, Any], key: str) -> dict[str, Any]:
    return state.setdefault(key, _DEFAULTS[key]())


def _all_shots(state: dict[str, Any]) -> list[dict[str, Any]]:
    shots: list[dict[str, Any]] = []
    for scene in state["m4"].get("scenes", []):
        for shot in scene.get("shots", []):
            shots.append(shot)
    return shots


def _find_shot(state: dict[str, Any], shot_id: str) -> tuple[dict, dict]:
    for scene in state["m4"].get("scenes", []):
        for shot in scene.get("shots", []):
            if shot.get("id") == shot_id:
                return scene, shot
    raise ValueError("Không tìm thấy Shot trong project.")


def _find_scene(state: dict[str, Any], scene_id: str) -> dict:
    scene = next(
        (item for item in state["m4"].get("scenes", []) if item.get("id") == scene_id),
        None,
    )
    if scene is None:
        raise ValueError("Không tìm thấy Scene trong project.")
    return scene


def _reorder(items: list[dict]) -> None:
    for index, item in enumerate(items):
        item["order"] = index


def _archive_m4(state: dict[str, Any], note: str) -> None:
    m4 = state["m4"]
    version = {
        "id": _new_id(),
        "created_at": _now(),
        "note": note,
        "scenes": deepcopy(m4.get("scenes", [])),
        "approved_scenes_id": m4.get("approved_scenes_id"),
    }
    m4.setdefault("scenes_versions", []).append(version)
    m4["current_version_id"] = version["id"]


def _mark_downstream(state: dict[str, Any], from_stage: str, reason: str) -> None:
    """Mark stages after ``from_stage`` for review without deleting results."""
    index = STAGE_ORDER.index(from_stage)
    for stage in STAGE_ORDER[index + 1:]:
        key = _STAGE_KEYS[stage]
        block = state.get(key) or {}
        if block.get("status") and block.get("status") != "not_started":
            block["status"] = "needs_revision"
            block["invalidated_reason"] = reason
            state["stage_status"][stage] = "needs_revision"


_STAGE_KEYS = {
    "scene_shot_planning": "m4",
    "storyboard": "m5",
    "asset_preparation": "m6",
    "video_generation": "m7",
    "voice_audio": "m8",
    "subtitle_timeline": "m9",
    "export": "m10",
}


def invalidate_downstream(state: dict[str, Any], reason: str, from_stage: str = "visual_bible") -> None:
    if from_stage == "visual_bible":
        _mark_downstream(state, "scene_shot_planning", reason)
    elif from_stage in STAGE_ORDER:
        _mark_downstream(state, from_stage, reason)


def _require_previous_approved(state: dict[str, Any], stage: str) -> None:
    index = STAGE_ORDER.index(stage)
    if index == 0:
        if state["stage_status"].get("visual_bible") != "approved":
            raise ValueError("Duyệt Visual Bible trước khi bắt đầu Scene & Shot Planning.")
        return
    previous = STAGE_ORDER[index - 1]
    if state["stage_status"].get(previous) != "approved":
        raise ValueError(
            f"Duyệt giai đoạn “{_STAGE_LABELS[previous]}” trước khi tiếp tục."
        )


_STAGE_LABELS = {
    "scene_shot_planning": "Scene & Shot Planning",
    "storyboard": "Storyboard",
    "asset_preparation": "Asset Preparation",
    "video_generation": "Video Generation",
    "voice_audio": "Voice & Audio",
    "subtitle_timeline": "Subtitle & Timeline",
    "export": "Export",
}


# ---------------------------------------------------------------------------
# M4 – Scene & Shot Planning
# ---------------------------------------------------------------------------

def _new_shot(order: int, scene_id: str) -> dict[str, Any]:
    shot = {
        "id": _new_id(),
        "order": order,
        "scene_id": scene_id,
        "script_section_id": None,
        "script_excerpt": "",
        "title": f"Shot {order + 1}",
        "description": "",
        "action": "",
        "character_ids": [],
        "environment_ids": [],
        "reference_ids": [],
        "environment": "",
        "camera_angle": "",
        "camera_movement": "",
        "composition": "",
        "emotion": "",
        "duration_seconds": 5,
        "image_prompt": "",
        "video_prompt": "",
        "status": "draft",
        "versions": [],
        "current_version_id": None,
    }
    return shot


def _record_initial_version(shot: dict[str, Any], source: str, note: str) -> None:
    shot["versions"].append(_new_shot_version(shot, source, note))
    shot["current_version_id"] = shot["versions"][-1]["id"]


def _new_scene(order: int, title: str = "") -> dict[str, Any]:
    return {
        "id": _new_id(),
        "order": order,
        "title": title or f"Scene {order + 1}",
        "summary": "",
        "script_section_id": None,
        "shots": [],
    }


def _normalize_generated_scene(item: dict[str, Any], order: int) -> dict[str, Any]:
    scene = _new_scene(order, str(item.get("title") or "").strip())
    scene["summary"] = str(item.get("summary") or "").strip()
    section_id = item.get("script_section_id")
    scene["script_section_id"] = str(section_id) if section_id else None
    for shot_order, raw in enumerate(item.get("shots") or []):
        shot = _new_shot(shot_order, scene["id"])
        shot["script_section_id"] = scene["script_section_id"]
        for field in _SHOT_TEXT_FIELDS:
            value = raw.get(field)
            if isinstance(value, str):
                shot[field] = value.strip()
        for field in _SHOT_LIST_FIELDS:
            value = raw.get(field)
            if isinstance(value, list):
                shot[field] = [str(v) for v in value if str(v).strip()]
        excerpt = raw.get("script_excerpt")
        if isinstance(excerpt, str):
            shot["script_excerpt"] = excerpt.strip()
        try:
            duration = int(raw.get("duration_seconds") or 5)
        except (TypeError, ValueError):
            duration = 5
        shot["duration_seconds"] = max(1, min(60, duration))
        shot["status"] = "generated"
        shot["versions"].append(_new_shot_version(shot, "ai", "Gemini tạo từ kịch bản"))
        shot["current_version_id"] = shot["versions"][-1]["id"]
        scene["shots"].append(shot)
    return scene


def begin_shot_planning(folder: Path) -> dict[str, Any]:
    state = _state(folder)
    _require_previous_approved(state, "scene_shot_planning")
    m4 = _stage(state, "m4")
    if m4.get("generation_status") == "processing":
        raise ValueError("Đang có một lượt tạo Shot chạy cho project này.")
    m4["generation_status"] = "processing"
    m4["last_generation_error"] = None
    state["stage_status"]["scene_shot_planning"] = "processing"
    state["current_stage"] = "scene_shot_planning"
    return _save(folder, state)


def shot_planning_context(folder: Path) -> dict[str, Any]:
    from studio import production

    state = _state(folder)
    snapshot = production.snapshot(folder)
    return {
        "inputs": {
            key: value for key, value in snapshot["inputs"].items()
            if key != "reference_images"
        },
        "selected_concept": snapshot.get("selected_concept") or {},
        "script_sections": snapshot.get("script_sections") or [],
        "bibles": _approved_bibles(snapshot),
    }


def _approved_bibles(snapshot: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    m3 = snapshot.get("m3") or {}
    for document_id, document in (m3.get("bibles") or {}).items():
        current = document.get("current") or {}
        content = current.get("content") or current.get("result") or {}
        result[document_id] = content
    return result


def record_shot_plan(
    folder: Path,
    scenes: list[dict[str, Any]],
    mode: str = "replace",
) -> dict[str, Any]:
    state = _state(folder)
    m4 = _stage(state, "m4")
    if not isinstance(scenes, list) or not scenes:
        m4["generation_status"] = "failed"
        m4["last_generation_error"] = "Gemini không trả Scene/Shot nào."
        state["stage_status"]["scene_shot_planning"] = "failed"
        return _save(folder, state)
    if mode not in {"replace", "append"}:
        raise ValueError("Chế độ ghi Shot không hợp lệ.")
    _archive_m4(state, "Trước khi ghi kết quả Gemini")
    normalized = [
        _normalize_generated_scene(item, index)
        for index, item in enumerate(scenes)
        if isinstance(item, dict)
    ]
    if not normalized:
        raise ValueError("Dữ liệu Scene/Shot Gemini trả về không hợp lệ.")
    if mode == "append":
        offset = len(m4.get("scenes") or [])
        for scene in normalized:
            scene["order"] = offset
            offset += 1
        m4["scenes"] = (m4.get("scenes") or []) + normalized
    else:
        m4["scenes"] = normalized
    _reorder(m4["scenes"])
    m4["generation_status"] = "completed"
    m4["approved_scenes_id"] = None
    state["stage_status"]["scene_shot_planning"] = "waiting_approval"
    state["current_stage"] = "scene_shot_planning"
    return _save(folder, state)


def fail_shot_planning(folder: Path, error: str = "") -> dict[str, Any]:
    state = _state(folder)
    m4 = _stage(state, "m4")
    m4["generation_status"] = "failed"
    m4["last_generation_error"] = error or "Tạo Shot thất bại."
    state["stage_status"]["scene_shot_planning"] = "failed"
    return _save(folder, state)


def add_scene(folder: Path, title: str = "") -> dict[str, Any]:
    state = _state(folder)
    m4 = _stage(state, "m4")
    _archive_m4(state, "Thêm Scene")
    m4["scenes"].append(_new_scene(len(m4["scenes"]), title))
    _touch_m4_editing(state)
    return _save(folder, state)


def update_scene(folder: Path, scene_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    state = _state(folder)
    scene = _find_scene(state, scene_id)
    allowed = {"title", "summary", "script_section_id"}
    unknown = set(patch) - allowed
    if unknown:
        raise ValueError("Trường Scene không được hỗ trợ.")
    _archive_m4(state, "Sửa Scene")
    for field in allowed & set(patch):
        value = patch[field]
        if value is not None and not isinstance(value, str):
            raise ValueError(f"Trường {field} của Scene phải là chuỗi.")
        scene[field] = (value or "").strip() if isinstance(value, str) else None
    _touch_m4_editing(state)
    return _save(folder, state)


def delete_scene(folder: Path, scene_id: str) -> dict[str, Any]:
    state = _state(folder)
    _find_scene(state, scene_id)
    _archive_m4(state, "Xóa Scene")
    state["m4"]["scenes"] = [
        scene for scene in state["m4"]["scenes"] if scene.get("id") != scene_id
    ]
    _reorder(state["m4"]["scenes"])
    _touch_m4_editing(state)
    return _save(folder, state)


def move_scene(folder: Path, scene_id: str, target_index: int) -> dict[str, Any]:
    state = _state(folder)
    scenes = state["m4"]["scenes"]
    scene = _find_scene(state, scene_id)
    _archive_m4(state, "Di chuyển Scene")
    scenes.remove(scene)
    index = max(0, min(len(scenes), int(target_index)))
    scenes.insert(index, scene)
    _reorder(scenes)
    _touch_m4_editing(state)
    return _save(folder, state)


def duplicate_scene(folder: Path, scene_id: str) -> dict[str, Any]:
    state = _state(folder)
    scenes = state["m4"]["scenes"]
    source = _find_scene(state, scene_id)
    _archive_m4(state, "Nhân bản Scene")
    clone = deepcopy(source)
    clone["id"] = _new_id()
    clone["title"] = source["title"] + " (bản sao)"
    for shot in clone["shots"]:
        shot["id"] = _new_id()
        shot["scene_id"] = clone["id"]
        shot["versions"] = []
        shot["current_version_id"] = None
        shot["versions"].append(_new_shot_version(shot, "manual", "Nhân bản Shot"))
        shot["current_version_id"] = shot["versions"][-1]["id"]
    scenes.insert(scenes.index(source) + 1, clone)
    _reorder(scenes)
    _touch_m4_editing(state)
    return _save(folder, state)


def add_shot(folder: Path, scene_id: str, after_shot_id: str | None = None) -> dict[str, Any]:
    state = _state(folder)
    scene = _find_scene(state, scene_id)
    _archive_m4(state, "Thêm Shot")
    shot = _new_shot(len(scene["shots"]), scene_id)
    shot["script_section_id"] = scene.get("script_section_id")
    _record_initial_version(shot, "manual", "Tạo Shot")
    if after_shot_id:
        index = next(
            (i for i, item in enumerate(scene["shots"]) if item.get("id") == after_shot_id),
            len(scene["shots"]) - 1,
        )
        scene["shots"].insert(index + 1, shot)
    else:
        scene["shots"].append(shot)
    _reorder(scene["shots"])
    _touch_m4_editing(state)
    return _save(folder, state)


def update_shot(
    folder: Path,
    shot_id: str,
    patch: dict[str, Any],
    note: str = "",
) -> dict[str, Any]:
    state = _state(folder)
    _, shot = _find_shot(state, shot_id)
    allowed = set(_SHOT_TEXT_FIELDS) | set(_SHOT_LIST_FIELDS) | {
        "duration_seconds", "script_section_id", "script_excerpt",
    }
    unknown = set(patch) - allowed
    if unknown:
        raise ValueError("Trường Shot không được hỗ trợ.")
    for field in _SHOT_TEXT_FIELDS:
        if field in patch and not isinstance(patch[field], str):
            raise ValueError(f"Trường {field} của Shot phải là chuỗi.")
    for field in _SHOT_LIST_FIELDS:
        if field in patch:
            value = patch[field]
            if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
                raise ValueError(f"Trường {field} của Shot phải là danh sách chuỗi.")
            patch[field] = list(dict.fromkeys(v.strip() for v in value if v.strip()))
    if "duration_seconds" in patch:
        try:
            duration = int(patch["duration_seconds"])
        except (TypeError, ValueError):
            raise ValueError("Thời lượng Shot phải là số nguyên.") from None
        if duration < 1 or duration > 60:
            raise ValueError("Thời lượng Shot phải trong khoảng 1–60 giây.")
        patch["duration_seconds"] = duration
    if "script_section_id" in patch and patch["script_section_id"] is not None:
        if not isinstance(patch["script_section_id"], str):
            raise ValueError("Liên kết section kịch bản của Shot không hợp lệ.")

    for field, value in patch.items():
        shot[field] = value.strip() if isinstance(value, str) and field in _SHOT_TEXT_FIELDS else value
    shot["status"] = "edited"
    shot["versions"].append(_new_shot_version(shot, "manual", note or "Sửa Shot"))
    shot["current_version_id"] = shot["versions"][-1]["id"]
    _touch_m4_editing(state)
    return _save(folder, state)


def delete_shot(folder: Path, shot_id: str) -> dict[str, Any]:
    state = _state(folder)
    scene, shot = _find_shot(state, shot_id)
    _archive_m4(state, "Xóa Shot")
    scene["shots"] = [item for item in scene["shots"] if item.get("id") != shot_id]
    _reorder(scene["shots"])
    for key in ("m5", "m6", "m7"):
        state.get(key, {}).get("shots", {}).pop(shot_id, None)
    _touch_m4_editing(state)
    return _save(folder, state)


def move_shot(
    folder: Path,
    shot_id: str,
    target_scene_id: str,
    target_index: int,
) -> dict[str, Any]:
    state = _state(folder)
    source_scene, shot = _find_shot(state, shot_id)
    target_scene = _find_scene(state, target_scene_id)
    _archive_m4(state, "Di chuyển Shot")
    source_scene["shots"].remove(shot)
    index = max(0, min(len(target_scene["shots"]), int(target_index)))
    target_scene["shots"].insert(index, shot)
    shot["scene_id"] = target_scene["id"]
    _reorder(source_scene["shots"])
    _reorder(target_scene["shots"])
    _touch_m4_editing(state)
    return _save(folder, state)


def duplicate_shot(folder: Path, shot_id: str) -> dict[str, Any]:
    state = _state(folder)
    scene, shot = _find_shot(state, shot_id)
    _archive_m4(state, "Nhân bản Shot")
    clone = deepcopy(shot)
    clone["id"] = _new_id()
    clone["title"] = shot["title"] + " (bản sao)"
    clone["versions"] = []
    clone["current_version_id"] = None
    clone["versions"].append(_new_shot_version(clone, "manual", "Nhân bản Shot"))
    clone["current_version_id"] = clone["versions"][-1]["id"]
    scene["shots"].insert(scene["shots"].index(shot) + 1, clone)
    _reorder(scene["shots"])
    _touch_m4_editing(state)
    return _save(folder, state)


def restore_shot_version(folder: Path, shot_id: str, version_id: str) -> dict[str, Any]:
    state = _state(folder)
    _, shot = _find_shot(state, shot_id)
    version = next((v for v in shot.get("versions", []) if v.get("id") == version_id), None)
    if version is None:
        raise ValueError("Không tìm thấy phiên bản Shot.")
    data = deepcopy(version["data"])
    for field in _SHOT_TEXT_FIELDS + _SHOT_LIST_FIELDS + ("duration_seconds", "script_section_id", "script_excerpt"):
        shot[field] = data.get(field)
    shot["versions"].append(_new_shot_version(shot, "restore", f"Khôi phục {version_id[:8]}"))
    shot["current_version_id"] = shot["versions"][-1]["id"]
    _touch_m4_editing(state)
    return _save(folder, state)


def _touch_m4_editing(state: dict[str, Any]) -> None:
    m4 = state["m4"]
    m4["approved_scenes_id"] = None
    if m4.get("status") == "approved":
        state["stage_status"]["scene_shot_planning"] = "needs_revision"
    elif m4.get("generation_status") == "completed":
        state["stage_status"]["scene_shot_planning"] = "waiting_approval"
    state["current_stage"] = "scene_shot_planning"
    invalidate_downstream(state, "scene_shot_changed", from_stage="scene_shot_planning")


def approve_shot_plan(folder: Path) -> dict[str, Any]:
    state = _state(folder)
    _require_previous_approved(state, "scene_shot_planning")
    scenes = state["m4"].get("scenes") or []
    shots = _all_shots(state)
    if not scenes or not shots:
        raise ValueError("Cần ít nhất một Scene có Shot trước khi duyệt.")
    for shot in shots:
        if not str(shot.get("description") or "").strip():
            raise ValueError(f"Shot “{shot.get('title')}” thiếu mô tả nội dung.")
        if not str(shot.get("video_prompt") or "").strip():
            raise ValueError(f"Shot “{shot.get('title')}” thiếu prompt video.")
    m4 = state["m4"]
    _archive_m4(state, "Duyệt Scene & Shot")
    m4["approved_scenes_id"] = m4["current_version_id"]
    m4["status"] = "approved"
    state["stage_status"]["scene_shot_planning"] = "approved"
    state["current_stage"] = "storyboard"
    return _save(folder, state)


def m4_summary(state: dict[str, Any]) -> dict[str, Any]:
    shots = _all_shots(state)
    return {
        "scene_count": len(state["m4"].get("scenes") or []),
        "shot_count": len(shots),
        "total_duration": sum(int(s.get("duration_seconds") or 0) for s in shots),
        "approved": bool(state["m4"].get("approved_scenes_id")),
    }


# ---------------------------------------------------------------------------
# M5 – Storyboard (image per Shot)
# ---------------------------------------------------------------------------

_STORYBOARD_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


def _shot_block(state: dict[str, Any], key: str, shot_id: str) -> dict[str, Any]:
    block = state[key].setdefault("shots", {}).setdefault(shot_id, {})
    block.setdefault("versions", [])
    block.setdefault("current_version_id", None)
    block.setdefault("approved_version_id", None)
    return block


def _storyboard_prompt(state: dict[str, Any], shot: dict[str, Any]) -> str:
    from studio import production

    m3 = state["m3"]
    style = _m3_version_content(m3["bibles"]["visual_style"])
    parts = [
        "Storyboard frame for a video shot. Single cinematic still image.",
        f"Shot: {shot.get('title') or ''}",
        f"Description: {shot.get('description') or ''}",
        f"Action: {shot.get('action') or ''}",
        f"Environment: {shot.get('environment') or ''}",
        f"Camera: {shot.get('camera_angle') or ''} {shot.get('camera_movement') or ''}".strip(),
        f"Composition: {shot.get('composition') or ''}",
        f"Emotion: {shot.get('emotion') or ''}",
        f"Aspect ratio: {(state['inputs'].get('aspect_ratio') or '16:9')}",
    ]
    if style.get("master_visual_prompt"):
        parts.append(f"Visual style: {style['master_visual_prompt']}")
    if shot.get("image_prompt"):
        parts.append(f"Image prompt: {shot['image_prompt']}")
    return "\n".join(part for part in parts if part.split(":", 1)[-1].strip())


def _m3_version_content(document: dict[str, Any]) -> dict[str, Any]:
    current = document.get("current") or {}
    content = current.get("content") or current.get("result") or {}
    return content if isinstance(content, dict) else {}


def _require_m4_approved(state: dict[str, Any]) -> None:
    if state["stage_status"].get("scene_shot_planning") != "approved":
        raise ValueError("Duyệt Scene & Shot Planning trước khi tiếp tục.")


def storyboard_context(folder: Path, shot_id: str) -> dict[str, Any]:
    state = _state(folder)
    _require_m4_approved(state)
    _, shot = _find_shot(state, shot_id)
    block = _shot_block(state, "m5", shot_id)
    references = _reference_paths(state, shot)
    return {
        "prompt": _storyboard_prompt(state, shot),
        "shot": shot,
        "settings": dict(state["m5"].get("image_settings") or {}),
        "references": references,
        "versions": block["versions"],
        "current_version_id": block["current_version_id"],
    }


def _reference_paths(state: dict[str, Any], shot: dict[str, Any]) -> list[str]:
    paths: list[str] = []
    images = state["m3"].get("images", {})
    for reference_id in shot.get("reference_ids") or []:
        image = images.get(reference_id)
        if image and image.get("active"):
            metadata = image.get("metadata") or {}
            if metadata.get("path"):
                paths.append(str(metadata["path"]))
    return paths


def begin_storyboard_generation(
    folder: Path,
    shot_id: str,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    state = _state(folder)
    _require_m4_approved(state)
    _find_shot(state, shot_id)
    block = _shot_block(state, "m5", shot_id)
    if block.get("status") == "processing":
        raise ValueError("Đang tạo ảnh storyboard cho Shot này.")
    if settings is not None:
        if not isinstance(settings, dict):
            raise ValueError("Cấu hình tạo ảnh không hợp lệ.")
        state["m5"]["image_settings"] = {
            key: settings[key] for key in ("model", "resolution", "aspectRatio")
            if isinstance(settings.get(key), str)
        }
    block["status"] = "processing"
    block["error"] = None
    state["m5"]["status"] = "processing"
    state["stage_status"]["storyboard"] = "processing"
    state["current_stage"] = "storyboard"
    return _save(folder, state)


def record_storyboard_version(
    folder: Path,
    shot_id: str,
    image_path: str,
    metadata: dict[str, Any] | None = None,
    prompt: str = "",
    source: str = "ai",
) -> dict[str, Any]:
    state = _state(folder)
    root = Path(folder).resolve()
    path = (root / image_path).resolve()
    if not path.is_file() or not path.is_relative_to(root):
        raise ValueError("Ảnh storyboard không thuộc project hoặc không tồn tại.")
    if path.suffix.lower() not in _STORYBOARD_EXTENSIONS:
        raise ValueError("Ảnh storyboard sai định dạng.")
    block = _shot_block(state, "m5", shot_id)
    version = {
        "id": _new_id(),
        "created_at": _now(),
        "number": len(block["versions"]) + 1,
        "source": source,
        "path": path.relative_to(root).as_posix(),
        "prompt": prompt,
        "metadata": metadata or {},
    }
    block["versions"].append(version)
    block["current_version_id"] = version["id"]
    block["approved_version_id"] = None
    block["status"] = "ready"
    state["m5"]["status"] = "ready"
    state["stage_status"]["storyboard"] = "waiting_approval"
    state["current_stage"] = "storyboard"
    return _save(folder, state)


def fail_storyboard_generation(folder: Path, shot_id: str, error: str) -> dict[str, Any]:
    state = _state(folder)
    block = _shot_block(state, "m5", shot_id)
    block["status"] = "failed"
    block["error"] = error[:400]
    state["m5"]["status"] = "failed"
    state["stage_status"]["storyboard"] = "failed"
    return _save(folder, state)


def set_storyboard_image_settings(folder: Path, settings: dict[str, Any]) -> dict[str, Any]:
    state = _state(folder)
    if not isinstance(settings, dict):
        raise ValueError("Cấu hình tạo ảnh không hợp lệ.")
    state["m5"]["image_settings"] = {
        key: settings[key] for key in ("model", "resolution", "aspectRatio")
        if isinstance(settings.get(key), str)
    }
    return _save(folder, state)


def select_storyboard_version(folder: Path, shot_id: str, version_id: str) -> dict[str, Any]:
    state = _state(folder)
    block = _shot_block(state, "m5", shot_id)
    if not any(v.get("id") == version_id for v in block["versions"]):
        raise ValueError("Không tìm thấy phiên bản storyboard.")
    block["current_version_id"] = version_id
    block["approved_version_id"] = None
    state["stage_status"]["storyboard"] = "waiting_approval"
    return _save(folder, state)


def begin_storyboard_reuse_as_start(folder: Path, shot_id: str, version_id: str) -> dict[str, Any]:
    """Người dùng xác nhận dùng ảnh storyboard làm Start Frame (M6)."""
    state = _state(folder)
    block = _shot_block(state, "m5", shot_id)
    version = next((v for v in block["versions"] if v.get("id") == version_id), None)
    if version is None:
        raise ValueError("Không tìm thấy phiên bản storyboard.")
    _, shot = _find_shot(state, shot_id)
    asset = _asset_block(state, shot_id)
    asset["start_frame"] = {
        "source": "storyboard",
        "path": version["path"],
        "version_id": version_id,
        "confirmed": True,
    }
    asset["status"] = "needs_review"
    state["stage_status"]["asset_preparation"] = "needs_revision"
    return _save(folder, state)


def approve_storyboard(folder: Path) -> dict[str, Any]:
    state = _state(folder)
    _require_m4_approved(state)
    shots = _all_shots(state)
    if not shots:
        raise ValueError("Chưa có Shot để duyệt storyboard.")
    missing = [
        shot["title"] for shot in shots
        if not (_shot_block(state, "m5", shot["id"]).get("current_version_id"))
    ]
    if missing:
        raise ValueError("Các Shot chưa có ảnh storyboard: " + ", ".join(missing[:5]))
    for shot in shots:
        block = _shot_block(state, "m5", shot["id"])
        block["approved_version_id"] = block["current_version_id"]
    state["m5"]["status"] = "approved"
    state["stage_status"]["storyboard"] = "approved"
    state["current_stage"] = "asset_preparation"
    return _save(folder, state)


register_approver("scene_shot_planning", approve_shot_plan)
register_approver("storyboard", approve_storyboard)


# ---------------------------------------------------------------------------
# M6 – Asset Preparation
# ---------------------------------------------------------------------------

_ASSET_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_ASSET_MAX_BYTES = 10 * 1024 * 1024


def _asset_block(state: dict[str, Any], shot_id: str) -> dict[str, Any]:
    block = state["m6"].setdefault("shots", {}).setdefault(shot_id, {})
    block.setdefault("start_frame", None)
    block.setdefault("end_frame", None)
    block.setdefault("character_refs", [])
    block.setdefault("environment_refs", [])
    block.setdefault("final_prompt", "")
    block.setdefault("model", "")
    block.setdefault("duration_seconds", None)
    block.setdefault("status", "draft")
    block.setdefault("checks", [])
    block.setdefault("versions", [])
    return block


def _image_size(path: Path) -> tuple[int, int]:
    try:
        from PIL import Image

        with Image.open(path) as image:
            return image.size
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Không đọc được ảnh: {path.name}") from exc


def _validate_image(state: dict[str, Any], folder: Path, relative: str, label: str) -> list[str]:
    root = Path(folder).resolve()
    path = (root / relative).resolve()
    if not path.is_file() or not path.is_relative_to(root):
        raise ValueError(f"{label}: ảnh không thuộc project hoặc không tồn tại.")
    if path.suffix.lower() not in _ASSET_EXTENSIONS:
        raise ValueError(f"{label}: định dạng ảnh không hỗ trợ.")
    issues: list[str] = []
    if path.stat().st_size > _ASSET_MAX_BYTES:
        issues.append(f"{label}: ảnh lớn hơn 10MB.")
    width, height = _image_size(path)
    if width * height > 40_000_000:
        issues.append(f"{label}: ảnh quá lớn ({width}x{height}).")
    return issues


def asset_context(folder: Path, shot_id: str) -> dict[str, Any]:
    state = _state(folder)
    if state["stage_status"].get("storyboard") != "approved":
        raise ValueError("Duyệt Storyboard trước khi chuẩn bị asset.")
    _, shot = _find_shot(state, shot_id)
    return {
        "shot": shot,
        "storyboard": _shot_block(state, "m5", shot_id),
        "asset": _asset_block(state, shot_id),
        "m4_settings": dict(state["m7"].get("settings") or {}),
    }


def update_asset(
    folder: Path,
    shot_id: str,
    patch: dict[str, Any],
) -> dict[str, Any]:
    state = _state(folder)
    if state["stage_status"].get("storyboard") != "approved":
        raise ValueError("Duyệt Storyboard trước khi chuẩn bị asset.")
    _find_shot(state, shot_id)
    block = _asset_block(state, shot_id)
    allowed = {
        "start_frame", "end_frame", "character_refs", "environment_refs",
        "final_prompt", "model", "duration_seconds",
    }
    unknown = set(patch) - allowed
    if unknown:
        raise ValueError("Trường asset không được hỗ trợ.")

    checks: list[str] = []
    root = Path(folder).resolve()
    for key in ("start_frame", "end_frame"):
        if key in patch:
            value = patch[key]
            if value is not None:
                if not isinstance(value, dict) or not isinstance(value.get("path"), str):
                    raise ValueError(f"{key} không hợp lệ.")
                checks.extend(_validate_image(state, folder, value["path"], key))
            block[key] = value
    for key in ("character_refs", "environment_refs"):
        if key in patch:
            value = patch[key]
            if not isinstance(value, list):
                raise ValueError(f"{key} không hợp lệ.")
            refs = []
            for item in value:
                if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                    raise ValueError(f"{key} không hợp lệ.")
                checks.extend(_validate_image(state, folder, item["path"], key))
                refs.append({"id": str(item.get("id") or ""), "path": item["path"]})
            block[key] = refs
    if "final_prompt" in patch:
        block["final_prompt"] = str(patch["final_prompt"] or "").strip()
    if "model" in patch:
        block["model"] = str(patch["model"] or "").strip()
    if "duration_seconds" in patch:
        value = patch["duration_seconds"]
        if value is not None:
            try:
                value = int(value)
            except (TypeError, ValueError):
                raise ValueError("Thời lượng phải là số nguyên.") from None
            if value < 1 or value > 60:
                raise ValueError("Thời lượng phải trong khoảng 1–60 giây.")
        block["duration_seconds"] = value

    if not block.get("final_prompt"):
        block["final_prompt"] = str(_find_shot(state, shot_id)[1].get("video_prompt") or "")
    if block.get("duration_seconds") is None:
        block["duration_seconds"] = int(_find_shot(state, shot_id)[1].get("duration_seconds") or 5)

    if block.get("start_frame") is None:
        checks.append("Thiếu Start Frame.")
    if not block.get("final_prompt"):
        checks.append("Thiếu prompt cuối cùng.")
    block["checks"] = checks
    block["status"] = "needs_review" if checks else "ready"
    block["versions"].append({
        "id": _new_id(),
        "created_at": _now(),
        "data": {
            key: deepcopy(block.get(key))
            for key in allowed
        },
    })
    state["m6"]["status"] = "editing"
    state["stage_status"]["asset_preparation"] = "waiting_approval"
    state["current_stage"] = "asset_preparation"
    return _save(folder, state)


def approve_assets(folder: Path) -> dict[str, Any]:
    state = _state(folder)
    if state["stage_status"].get("storyboard") != "approved":
        raise ValueError("Duyệt Storyboard trước khi chuẩn bị asset.")
    shots = _all_shots(state)
    blocking = []
    for shot in shots:
        block = state["m6"].get("shots", {}).get(shot["id"])
        if not block or block.get("status") != "ready" or block.get("checks"):
            blocking.append(shot["title"])
    if blocking:
        raise ValueError("Asset chưa sẵn sàng cho các Shot: " + ", ".join(blocking[:5]))
    state["m6"]["status"] = "approved"
    state["stage_status"]["asset_preparation"] = "approved"
    state["current_stage"] = "video_generation"
    return _save(folder, state)


register_approver("asset_preparation", approve_assets)


# ---------------------------------------------------------------------------
# M7 – Video Generation
# ---------------------------------------------------------------------------

def all_shots(state: dict[str, Any]) -> list[dict[str, Any]]:
    return _all_shots(state)


def _video_block(state: dict[str, Any], shot_id: str) -> dict[str, Any]:
    block = state["m7"].setdefault("shots", {}).setdefault(shot_id, {})
    block.setdefault("status", "pending")
    block.setdefault("run_id", "")
    block.setdefault("provider_job_id", "")
    block.setdefault("idempotency", "")
    block.setdefault("output_path", "")
    block.setdefault("model", "")
    block.setdefault("duration_seconds", None)
    block.setdefault("prompt", "")
    block.setdefault("error", None)
    block.setdefault("attempts", 0)
    block.setdefault("versions", [])
    block.setdefault("cost", None)
    block.setdefault("started_at", None)
    block.setdefault("finished_at", None)
    return block


def set_video_generation_settings(
    folder: Path,
    concurrency: int | None = None,
    model: str | None = None,
    settings: dict | None = None,
) -> dict[str, Any]:
    state = _state(folder)
    m7 = state["m7"]
    if concurrency is not None:
        try:
            value = int(concurrency)
        except (TypeError, ValueError):
            raise ValueError("Concurrency phải là số nguyên.") from None
        if value < 1 or value > 8:
            raise ValueError("Concurrency phải trong khoảng 1–8.")
        m7["concurrency"] = value
    if model is not None:
        m7["model"] = str(model).strip()
    if settings is not None:
        if not isinstance(settings, dict):
            raise ValueError("Cấu hình video không hợp lệ.")
        m7["settings"] = {
            key: settings[key]
            for key in ("resolution", "aspectRatio", "durationSeconds", "model")
            if isinstance(settings.get(key), (str, int, float))
        }
    return _save(folder, state)


def _final_prompt(asset: dict[str, Any]) -> str:
    return str(asset.get("final_prompt") or "").strip()


def _idempotency(shot: dict[str, Any], asset: dict[str, Any], model: str) -> str:
    payload = {
        "shot": shot.get("id"),
        "prompt": _final_prompt(asset),
        "start": (asset.get("start_frame") or {}).get("path"),
        "end": (asset.get("end_frame") or {}).get("path"),
        "model": model,
        "duration": asset.get("duration_seconds"),
    }
    return "sb-" + _sha(payload)[:32]


def prepare_video_job(folder: Path, shot_id: str) -> dict[str, Any]:
    state = _state(folder)
    _, shot = _find_shot(state, shot_id)
    asset = _asset_block(state, shot_id)
    if asset.get("status") != "ready" or asset.get("checks"):
        raise ValueError(f"Shot “{shot.get('title')}” chưa sẵn sàng asset.")
    block = _video_block(state, shot_id)
    if block["status"] in {"success"}:
        return _save(folder, state)
    model = (
        block.get("model")
        or asset.get("model")
        or state["m7"].get("model")
        or "2.6"
    )
    block["model"] = str(model).split(" — ")[0].strip()
    block["duration_seconds"] = asset.get("duration_seconds")
    block["prompt"] = _final_prompt(asset)
    block["idempotency"] = _idempotency(shot, asset, block["model"])
    if block["status"] in {"failed", "canceled", "pending"}:
        block["status"] = "queued"
        block["error"] = None
        block["attempts"] += 1
    state["m7"]["status"] = "processing"
    state["stage_status"]["video_generation"] = "processing"
    state["current_stage"] = "video_generation"
    return _save(folder, state)


def video_job_payload(folder: Path, shot_id: str) -> dict[str, Any]:
    state = _state(folder)
    _, shot = _find_shot(state, shot_id)
    asset = _asset_block(state, shot_id)
    block = _video_block(state, shot_id)
    start = (asset.get("start_frame") or {}).get("path")
    end = (asset.get("end_frame") or {}).get("path")
    settings = state["m7"].get("settings") or {}
    return {
        "shot_id": shot_id,
        "prompt": block.get("prompt") or _final_prompt(asset),
        "model": block.get("model") or "2.6",
        "duration_seconds": block.get("duration_seconds") or 5,
        "aspectRatio": settings.get("aspectRatio") or state["inputs"].get("aspect_ratio") or "16:9",
        "resolution": settings.get("resolution") or "720p",
        "video_mode": "start_end_to_video" if end else "image_to_video",
        "start_path": start,
        "end_path": end,
        "idempotency": block.get("idempotency") or _idempotency(shot, asset, block.get("model") or "2.6"),
    }


def mark_video_submitted(
    folder: Path,
    shot_id: str,
    status: str,
    run_id: str = "",
    job_idempotency: str = "",
) -> dict[str, Any]:
    state = _state(folder)
    block = _video_block(state, shot_id)
    block["status"] = status
    if run_id:
        block["run_id"] = run_id
    if job_idempotency:
        block["idempotency"] = job_idempotency
    if status == "processing" and not block.get("started_at"):
        block["started_at"] = _now()
    return _save(folder, state)


def record_video_success(
    folder: Path,
    shot_id: str,
    output_path: str,
    run_id: str = "",
    provider_job_id: str = "",
) -> dict[str, Any]:
    state = _state(folder)
    root = Path(folder).resolve()
    path = (root / output_path).resolve()
    if not path.is_file() or not path.is_relative_to(root):
        raise ValueError("Video đầu ra không thuộc project hoặc không tồn tại.")
    block = _video_block(state, shot_id)
    block["status"] = "success"
    block["output_path"] = path.relative_to(root).as_posix()
    block["run_id"] = run_id or block.get("run_id")
    block["provider_job_id"] = provider_job_id or block.get("provider_job_id")
    block["error"] = None
    block["finished_at"] = _now()
    block["versions"].append({
        "id": _new_id(),
        "created_at": _now(),
        "output_path": block["output_path"],
        "run_id": block["run_id"],
        "model": block.get("model"),
        "duration_seconds": block.get("duration_seconds"),
        "prompt": block.get("prompt"),
    })
    _refresh_m7_state(state)
    return _save(folder, state)


def record_video_failure(folder: Path, shot_id: str, error: str) -> dict[str, Any]:
    state = _state(folder)
    block = _video_block(state, shot_id)
    if block["status"] == "success":
        return _save(folder, state)
    block["status"] = "failed"
    block["error"] = str(error)[:400]
    block["finished_at"] = _now()
    _refresh_m7_state(state)
    return _save(folder, state)


def cancel_video(folder: Path, shot_id: str) -> dict[str, Any]:
    state = _state(folder)
    block = _video_block(state, shot_id)
    if block["status"] in {"success", "failed", "canceled"}:
        return _save(folder, state)
    # Provider hủy theo khả năng: chỉ đánh dấu cục bộ, không xóa kết quả đã có.
    block["status"] = "canceled"
    block["error"] = "Đã hủy yêu cầu cục bộ; provider có thể vẫn hoàn tất job."
    _refresh_m7_state(state)
    return _save(folder, state)


def _refresh_m7_state(state: dict[str, Any]) -> None:
    statuses = [
        _video_block(state, shot["id"]).get("status")
        for shot in _all_shots(state)
    ]
    if not statuses:
        overall = "not_started"
    elif all(item == "success" for item in statuses):
        overall = "completed"
    elif any(item in {"queued", "processing", "running"} for item in statuses):
        overall = "processing"
    elif any(item == "success" for item in statuses):
        overall = "partial"
    else:
        overall = "failed"
    state["m7"]["status"] = overall
    if overall == "completed":
        state["stage_status"]["video_generation"] = "waiting_approval"
    elif overall in {"failed", "partial"}:
        state["stage_status"]["video_generation"] = "failed"
    elif overall == "processing":
        state["stage_status"]["video_generation"] = "processing"


def recover_video_generation(folder: Path) -> dict[str, Any]:
    """Đánh dấu các job đang chạy dở sau khi khởi động lại để có thể resume."""
    state = _state(folder)
    changed = False
    for block in state["m7"].get("shots", {}).values():
        if block.get("status") in {"processing", "running"}:
            block["status"] = "interrupted"
            block["error"] = "Ứng dụng/server khởi động lại khi Shot đang chạy; có thể tiếp tục."
            changed = True
    if changed:
        _refresh_m7_state(state)
        return _save(folder, state)
    return _save(folder, state)


def pending_video_runs(folder: Path) -> list[dict[str, Any]]:
    """Các shot từng gửi đi nhưng chưa có video cục bộ (có thể đã xong bên provider)."""
    state = _state(folder)
    pending = []
    for shot in _all_shots(state):
        block = _video_block(state, shot["id"])
        if block.get("status") == "success" or not block.get("run_id"):
            continue
        pending.append({
            "shot_id": shot["id"],
            "title": shot.get("title"),
            "run_id": block["run_id"],
            "status": block.get("status"),
        })
    return pending


def approve_video_generation(folder: Path) -> dict[str, Any]:
    state = _state(folder)
    shots = _all_shots(state)
    failed = [
        shot["title"] for shot in shots
        if _video_block(state, shot["id"]).get("status") != "success"
    ]
    if failed:
        raise ValueError("Các Shot chưa có video thành công: " + ", ".join(failed[:5]))
    state["m7"]["status"] = "approved"
    state["stage_status"]["video_generation"] = "approved"
    state["current_stage"] = "voice_audio"
    return _save(folder, state)


register_approver("video_generation", approve_video_generation)


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# M8 – Voice & Audio
# ---------------------------------------------------------------------------

_AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".ogg"}


def _audio_duration_seconds(path: Path) -> float | None:
    try:
        import wave

        if path.suffix.lower() == ".wav":
            with wave.open(str(path), "rb") as handle:
                return handle.getnframes() / float(handle.getframerate() or 1)
    except Exception:  # noqa: BLE001
        pass
    try:
        from mutagen.mp3 import MP3

        return float(MP3(str(path)).info.length)
    except Exception:  # noqa: BLE001
        return None


def voice_settings(folder: Path, patch: dict[str, Any] | None = None) -> dict[str, Any]:
    state = _state(folder)
    m8 = state["m8"]
    if patch is not None:
        if not isinstance(patch, dict):
            raise ValueError("Cấu hình voice không hợp lệ.")
        if "voice_id" in patch:
            m8["voice_id"] = str(patch["voice_id"] or "").strip()
        if "voice_name" in patch:
            m8["voice_name"] = str(patch["voice_name"] or "").strip()
        if "model_id" in patch:
            m8["model_id"] = str(patch["model_id"] or "").strip()
        if "settings" in patch:
            settings = patch["settings"]
            if not isinstance(settings, dict):
                raise ValueError("Tham số voice không hợp lệ.")
            for key in ("stability", "similarity_boost", "speed"):
                if key in settings:
                    try:
                        value = float(settings[key])
                    except (TypeError, ValueError):
                        raise ValueError(f"{key} phải là số.") from None
                    m8["settings"][key] = value
        return _save(folder, state)
    return dict(m8)


def _script_sections_for_voice(state: dict[str, Any]) -> list[dict[str, Any]]:
    from studio import production

    return production._current_script_sections(state)


def prepare_voice_segments(folder: Path) -> dict[str, Any]:
    state = _state(folder)
    sections = _script_sections_for_voice(state)
    if not sections:
        raise ValueError("Chưa có kịch bản để tạo voice-over.")
    m8 = state["m8"]
    existing = {segment.get("section_id"): segment for segment in m8.get("segments") or []}
    segments = []
    for section in sections:
        segment = existing.get(section["id"]) or {
            "id": _new_id(),
            "section_id": section["id"],
            "section_title": section.get("title"),
            "versions": [],
            "current_version_id": None,
            "status": "draft",
            "error": None,
        }
        segment["text"] = str(section.get("narration") or "").strip()
        segment["section_title"] = section.get("title")
        segments.append(segment)
    m8["segments"] = segments
    return _save(folder, state)


def voice_segment_payload(folder: Path, segment_id: str) -> dict[str, Any]:
    state = _state(folder)
    m8 = state["m8"]
    segment = next(
        (item for item in m8.get("segments") or [] if item.get("id") == segment_id),
        None,
    )
    if segment is None:
        raise ValueError("Không tìm thấy đoạn voice-over.")
    if not m8.get("voice_id"):
        raise ValueError("Chọn voice ElevenLabs trước khi tạo voice-over.")
    if not segment.get("text"):
        raise ValueError("Đoạn voice-over không có nội dung.")
    if segment.get("status") == "processing":
        raise ValueError("Đang tạo audio cho đoạn này.")
    segment["status"] = "processing"
    segment["error"] = None
    m8["status"] = "processing"
    state["stage_status"]["voice_audio"] = "processing"
    state["current_stage"] = "voice_audio"
    _save(folder, state)
    return {
        "segment_id": segment_id,
        "text": segment["text"],
        "voice_id": m8["voice_id"],
        "model_id": m8.get("model_id") or "",
        "settings": dict(m8.get("settings") or {}),
    }


def record_voice_segment(
    folder: Path,
    segment_id: str,
    audio_path: str,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    state = _state(folder)
    root = Path(folder).resolve()
    path = (root / audio_path).resolve()
    if not path.is_file() or not path.is_relative_to(root):
        raise ValueError("Audio voice-over không thuộc project hoặc không tồn tại.")
    if path.suffix.lower() not in _AUDIO_EXTENSIONS:
        raise ValueError("Audio voice-over sai định dạng.")
    m8 = state["m8"]
    segment = next(
        (item for item in m8.get("segments") or [] if item.get("id") == segment_id),
        None,
    )
    if segment is None:
        raise ValueError("Không tìm thấy đoạn voice-over.")
    duration = _audio_duration_seconds(path)
    version = {
        "id": _new_id(),
        "created_at": _now(),
        "number": len(segment["versions"]) + 1,
        "path": path.relative_to(root).as_posix(),
        "duration_seconds": duration,
        "voice_id": m8.get("voice_id"),
        "metadata": metadata or {},
    }
    segment["versions"].append(version)
    segment["current_version_id"] = version["id"]
    segment["status"] = "ready"
    segment["error"] = None
    _refresh_voice_state(state)
    return _save(folder, state)


def fail_voice_segment(folder: Path, segment_id: str, error: str) -> dict[str, Any]:
    state = _state(folder)
    segment = next(
        (item for item in state["m8"].get("segments") or [] if item.get("id") == segment_id),
        None,
    )
    if segment is not None:
        segment["status"] = "failed"
        segment["error"] = str(error)[:400]
    _refresh_voice_state(state)
    return _save(folder, state)


def _refresh_voice_state(state: dict[str, Any]) -> None:
    segments = state["m8"].get("segments") or []
    if not segments:
        overall = "not_started"
    elif all(segment.get("current_version_id") for segment in segments):
        overall = "completed"
    elif any(segment.get("status") == "processing" for segment in segments):
        overall = "processing"
    elif any(segment.get("status") == "failed" for segment in segments):
        overall = "failed"
    else:
        overall = "partial"
    state["m8"]["status"] = overall
    if overall == "completed":
        state["stage_status"]["voice_audio"] = "waiting_approval"
    elif overall == "failed":
        state["stage_status"]["voice_audio"] = "failed"
    elif overall == "processing":
        state["stage_status"]["voice_audio"] = "processing"


def add_music_asset(
    folder: Path,
    kind: str,
    path: str,
    label: str = "",
    start_seconds: float | None = None,
    end_seconds: float | None = None,
) -> dict[str, Any]:
    state = _state(folder)
    if kind not in {"music", "sfx"}:
        raise ValueError("Loại asset âm thanh không hợp lệ.")
    root = Path(folder).resolve()
    resolved = (root / path).resolve()
    if not resolved.is_file() or not resolved.is_relative_to(root):
        raise ValueError("File âm thanh không thuộc project hoặc không tồn tại.")
    if resolved.suffix.lower() not in _AUDIO_EXTENSIONS:
        raise ValueError("File âm thanh sai định dạng.")
    item = {
        "id": _new_id(),
        "label": label or resolved.name,
        "path": resolved.relative_to(root).as_posix(),
        "duration_seconds": _audio_duration_seconds(resolved),
        "start_seconds": start_seconds,
        "end_seconds": end_seconds,
        "created_at": _now(),
    }
    state["m8"].setdefault(kind, []).append(item)
    return _save(folder, state)


def remove_music_asset(folder: Path, kind: str, asset_id: str) -> dict[str, Any]:
    state = _state(folder)
    if kind not in {"music", "sfx"}:
        raise ValueError("Loại asset âm thanh không hợp lệ.")
    state["m8"][kind] = [
        item for item in state["m8"].get(kind, []) if item.get("id") != asset_id
    ]
    return _save(folder, state)


def approve_voice_audio(folder: Path) -> dict[str, Any]:
    state = _state(folder)
    if state["stage_status"].get("video_generation") != "approved":
        raise ValueError("Duyệt Video Generation trước khi tiếp tục.")
    segments = state["m8"].get("segments") or []
    missing = [
        segment.get("section_title") for segment in segments
        if not segment.get("current_version_id")
    ]
    if segments and missing:
        raise ValueError("Các đoạn voice chưa có audio: " + ", ".join(map(str, missing[:5])))
    state["m8"]["status"] = "approved"
    state["stage_status"]["voice_audio"] = "approved"
    state["current_stage"] = "subtitle_timeline"
    return _save(folder, state)


register_approver("voice_audio", approve_voice_audio)


# ---------------------------------------------------------------------------
# M9 – Subtitle & Timeline
# ---------------------------------------------------------------------------

def _srt_time(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def _parse_srt_time(value: str) -> float:
    match = re.fullmatch(r"(\d+):(\d{2}):(\d{2})[,.](\d{3})", value.strip())
    if not match:
        raise ValueError(f"Mốc thời gian SRT không hợp lệ: {value}")
    h, m, s, ms = (int(part) for part in match.groups())
    return h * 3600 + m * 60 + s + ms / 1000


def subtitles_to_srt(subtitles: list[dict[str, Any]]) -> str:
    lines = []
    for index, item in enumerate(subtitles, start=1):
        start = float(item.get("start_seconds") or 0)
        end = float(item.get("end_seconds") or 0)
        lines.append(str(index))
        lines.append(f"{_srt_time(start)} --> {_srt_time(end)}")
        lines.append(str(item.get("text") or "").strip())
        lines.append("")
    return "\n".join(lines)


def parse_srt(text: str) -> list[dict[str, Any]]:
    if not isinstance(text, str):
        raise ValueError("SRT không hợp lệ.")
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip())
    result = []
    for block in blocks:
        lines = [line for line in block.split("\n") if line.strip()]
        if len(lines) < 3:
            continue
        time_index = next(
            (i for i, line in enumerate(lines) if "-->" in line),
            None,
        )
        if time_index is None:
            continue
        start_raw, _, end_raw = lines[time_index].partition("-->")
        start = _parse_srt_time(start_raw)
        end = _parse_srt_time(end_raw.strip().split(" ")[0])
        result.append({
            "id": _new_id(),
            "start_seconds": start,
            "end_seconds": end,
            "text": " ".join(lines[time_index + 1:]).strip(),
        })
    return result


def _video_duration(state: dict[str, Any], shot_id: str) -> float:
    block = state["m7"].get("shots", {}).get(shot_id) or {}
    duration = block.get("duration_seconds")
    try:
        return float(duration or 0)
    except (TypeError, ValueError):
        return 0.0


def build_timeline(folder: Path) -> dict[str, Any]:
    state = _state(folder)
    if state["stage_status"].get("video_generation") != "approved":
        raise ValueError("Duyệt Video Generation trước khi dựng timeline.")
    shots = _all_shots(state)
    if not shots:
        raise ValueError("Chưa có Shot để dựng timeline.")
    video_track: list[dict[str, Any]] = []
    audio_track: list[dict[str, Any]] = []
    cursor = 0.0
    segments = {segment.get("section_id"): segment for segment in state["m8"].get("segments") or []}
    for shot in shots:
        video = state["m7"].get("shots", {}).get(shot["id"]) or {}
        if video.get("status") != "success":
            raise ValueError(f"Shot “{shot.get('title')}” chưa có video thành công.")
        duration = _video_duration(state, shot["id"])
        video_track.append({
            "id": _new_id(),
            "kind": "video",
            "shot_id": shot["id"],
            "title": shot.get("title"),
            "path": video.get("output_path"),
            "start_seconds": cursor,
            "end_seconds": cursor + duration,
            "duration_seconds": duration,
        })
        segment = segments.get(shot.get("script_section_id"))
        if segment and segment.get("current_version_id"):
            version = next(
                (v for v in segment["versions"] if v["id"] == segment["current_version_id"]),
                None,
            )
            if version:
                audio_duration = float(version.get("duration_seconds") or duration)
                audio_track.append({
                    "id": _new_id(),
                    "kind": "voice",
                    "path": version["path"],
                    "start_seconds": cursor,
                    "end_seconds": cursor + audio_duration,
                    "duration_seconds": audio_duration,
                    "shot_id": shot["id"],
                })
        cursor += duration
    for kind in ("music", "sfx"):
        for item in state["m8"].get(kind) or []:
            start = float(item.get("start_seconds") or 0)
            end = item.get("end_seconds")
            audio_track.append({
                "id": item["id"],
                "kind": kind,
                "label": item.get("label"),
                "path": item.get("path"),
                "start_seconds": start,
                "end_seconds": float(end) if end is not None
                else start + float(item.get("duration_seconds") or 0),
            })
    issues = _timeline_issues(video_track, audio_track, cursor)
    timeline = {
        "tracks": [
            {"id": "video", "kind": "video", "items": video_track},
            {"id": "audio", "kind": "audio", "items": audio_track},
        ],
        "duration_seconds": cursor,
        "issues": issues,
        "built_at": _now(),
    }
    state["m9"]["timeline"] = timeline
    state["m9"]["status"] = "ready"
    state["stage_status"]["subtitle_timeline"] = "waiting_approval"
    state["current_stage"] = "subtitle_timeline"
    return _save(folder, state)


def _timeline_issues(
    video_track: list[dict[str, Any]],
    audio_track: list[dict[str, Any]],
    total: float,
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for item in video_track:
        if item["end_seconds"] - item["start_seconds"] <= 0:
            issues.append({"kind": "zero_length", "item_id": item["id"]})
    for item in audio_track:
        if item["start_seconds"] < 0 or item["end_seconds"] > total + 0.001:
            issues.append({"kind": "out_of_bounds", "item_id": item["id"]})
        if item["end_seconds"] <= item["start_seconds"]:
            issues.append({"kind": "invalid_range", "item_id": item["id"]})
    voice = sorted(
        (item for item in audio_track if item["kind"] == "voice"),
        key=lambda item: item["start_seconds"],
    )
    for previous, current in zip(voice, voice[1:]):
        if current["start_seconds"] < previous["end_seconds"] - 0.001:
            issues.append({
                "kind": "overlap",
                "item_id": current["id"],
                "with": previous["id"],
            })
    return issues


def generate_subtitles(folder: Path, source: str = "script") -> dict[str, Any]:
    state = _state(folder)
    if source not in {"script", "voice"}:
        raise ValueError("Nguồn subtitle không hợp lệ.")
    timeline = state["m9"].get("timeline") or {}
    video_items = next(
        (track["items"] for track in timeline.get("tracks", []) if track.get("kind") == "video"),
        [],
    )
    if not video_items:
        raise ValueError("Dựng timeline trước khi tạo subtitle.")
    from studio import production

    sections = {section["id"]: section for section in production._current_script_sections(state)}
    segments = {segment.get("section_id"): segment for segment in state["m8"].get("segments") or []}
    subtitles = []
    for item in video_items:
        shot = _find_shot(state, item["shot_id"])[1]
        section = sections.get(shot.get("script_section_id"))
        text = str((section or {}).get("narration") or "").strip()
        start, end = item["start_seconds"], item["end_seconds"]
        if source == "voice":
            segment = segments.get(shot.get("script_section_id"))
            if segment and segment.get("current_version_id"):
                version = next(
                    (v for v in segment["versions"] if v["id"] == segment["current_version_id"]),
                    None,
                )
                if version:
                    end = min(end, start + float(version.get("duration_seconds") or (end - start)))
        if text and end > start:
            subtitles.append({
                "id": _new_id(),
                "shot_id": item["shot_id"],
                "section_id": shot.get("script_section_id"),
                "start_seconds": start,
                "end_seconds": end,
                "text": text,
            })
    state["m9"]["subtitles"] = subtitles
    state["m9"]["subtitle_source"] = source
    state["stage_status"]["subtitle_timeline"] = "waiting_approval"
    return _save(folder, state)


def update_subtitles(
    folder: Path,
    subtitles: list[dict[str, Any]] | None = None,
    srt: str | None = None,
) -> dict[str, Any]:
    state = _state(folder)
    if srt is not None:
        parsed = parse_srt(srt)
    else:
        if not isinstance(subtitles, list):
            raise ValueError("Danh sách subtitle không hợp lệ.")
        parsed = []
        for item in subtitles:
            if not isinstance(item, dict):
                raise ValueError("Subtitle không hợp lệ.")
            start = float(item.get("start_seconds") or 0)
            end = float(item.get("end_seconds") or 0)
            if end <= start:
                raise ValueError("Subtitle có thời gian kết thúc không lớn hơn bắt đầu.")
            text = str(item.get("text") or "").strip()
            if not text:
                raise ValueError("Subtitle không được để trống nội dung.")
            parsed.append({
                "id": str(item.get("id") or _new_id()),
                "shot_id": item.get("shot_id"),
                "section_id": item.get("section_id"),
                "start_seconds": start,
                "end_seconds": end,
                "text": text,
            })
    parsed.sort(key=lambda item: item["start_seconds"])
    state["m9"]["subtitles"] = parsed
    # Chỉnh subtitle không sửa nội dung kịch bản gốc.
    state["stage_status"]["subtitle_timeline"] = "waiting_approval"
    return _save(folder, state)


def approve_timeline(folder: Path) -> dict[str, Any]:
    state = _state(folder)
    if state["stage_status"].get("voice_audio") != "approved":
        raise ValueError("Duyệt Voice & Audio trước khi tiếp tục.")
    if not state["m9"].get("timeline"):
        raise ValueError("Dựng timeline trước khi duyệt.")
    blocking = [
        issue for issue in state["m9"]["timeline"].get("issues", [])
        if issue.get("kind") in {"invalid_range", "zero_length", "out_of_bounds"}
    ]
    if blocking:
        raise ValueError("Timeline còn lỗi thời gian cần sửa.")
    state["m9"]["status"] = "approved"
    state["stage_status"]["subtitle_timeline"] = "approved"
    state["current_stage"] = "export"
    return _save(folder, state)


register_approver("subtitle_timeline", approve_timeline)


# ---------------------------------------------------------------------------
# M10 – Export & CapCut bundle
# ---------------------------------------------------------------------------

def export_plan(folder: Path, output_name: str = "") -> dict[str, Any]:
    state = _state(folder)
    if state["stage_status"].get("subtitle_timeline") != "approved":
        raise ValueError("Duyệt Subtitle & Timeline trước khi export.")
    name = re.sub(r"[^\w\-]+", "_", (output_name or "").strip())[:60]
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder_name = f"export_{stamp}" + (f"_{name}" if name else "")
    root = Path(folder).resolve()
    destination = root / "exports" / folder_name
    suffix = 1
    while destination.exists():
        destination = root / "exports" / f"{folder_name}_{suffix}"
        suffix += 1
    return {
        "timeline": state["m9"].get("timeline"),
        "subtitles": state["m9"].get("subtitles") or [],
        "destination": destination.relative_to(root).as_posix(),
    }


def write_export(
    folder: Path,
    destination: str,
    timeline: dict[str, Any],
    subtitles: list[dict[str, Any]],
    copy_assets: list[dict[str, str]],
) -> dict[str, Any]:
    """Ghi bundle export: timeline JSON, SRT, manifest và copy asset."""
    root = Path(folder).resolve()
    target = (root / destination).resolve()
    if not target.is_relative_to(root) or target.exists():
        raise ValueError("Thư mục export không hợp lệ hoặc đã tồn tại.")
    (target / "assets").mkdir(parents=True)
    manifest = {
        "created_at": _now(),
        "project_name": None,
        "timeline_seconds": timeline.get("duration_seconds"),
        "files": [],
    }
    timeline_doc = {
        "version": 1,
        "tracks": timeline.get("tracks", []),
        "duration_seconds": timeline.get("duration_seconds"),
    }
    (target / "timeline.json").write_text(
        json.dumps(timeline_doc, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    (target / "subtitles.srt").write_text(subtitles_to_srt(subtitles), encoding="utf-8")
    manifest["files"].extend(["timeline.json", "subtitles.srt"])
    for item in copy_assets:
        source = (root / item["path"]).resolve()
        if not source.is_file() or not source.is_relative_to(root):
            raise ValueError(f"Asset export không tồn tại: {item['path']}")
        kind_dir = target / "assets" / item.get("kind", "misc")
        kind_dir.mkdir(parents=True, exist_ok=True)
        written = kind_dir / item["name"]
        if written.exists():
            continue
        written.write_bytes(source.read_bytes())
        manifest["files"].append(written.relative_to(target).as_posix())
    (target / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    return {"destination": destination, "manifest": manifest}


def record_export(folder: Path, result: dict[str, Any]) -> dict[str, Any]:
    state = _state(folder)
    entry = {
        "id": _new_id(),
        "created_at": _now(),
        "destination": result["destination"],
        "manifest": result.get("manifest") or {},
    }
    state["m10"]["exports"].append(entry)
    state["m10"]["last_export"] = entry
    state["m10"]["status"] = "ready"
    state["stage_status"]["export"] = "waiting_approval"
    state["current_stage"] = "export"
    return _save(folder, state)


def verify_export(folder: Path, destination: str) -> dict[str, Any]:
    root = Path(folder).resolve()
    target = (root / destination).resolve()
    if not target.is_dir() or not target.is_relative_to(root):
        raise ValueError("Không tìm thấy thư mục export.")
    manifest_path = target / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError("Thiếu manifest.json trong thư mục export.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    missing = [name for name in manifest.get("files", []) if not (target / name).is_file()]
    timeline = json.loads((target / "timeline.json").read_text(encoding="utf-8"))
    referenced = [
        item.get("path") for track in timeline.get("tracks", [])
        for item in track.get("items", []) if item.get("path")
    ]
    missing_refs = [path for path in referenced if not (root / path).is_file()]
    return {
        "ok": not missing and not missing_refs,
        "missing_files": missing,
        "missing_timeline_references": missing_refs,
    }


def approve_export(folder: Path) -> dict[str, Any]:
    state = _state(folder)
    last = state["m10"].get("last_export")
    if not last:
        raise ValueError("Export ít nhất một lần trước khi duyệt.")
    check = verify_export(folder, last["destination"])
    if not check["ok"]:
        raise ValueError("Gói export còn thiếu file hoặc tham chiếu không hợp lệ.")
    state["m10"]["status"] = "approved"
    state["stage_status"]["export"] = "approved"
    return _save(folder, state)


register_approver("export", approve_export)


# ---------------------------------------------------------------------------
# Generic stage approval (M4-M10)
# ---------------------------------------------------------------------------

def approve_stage(folder: Path, stage_id: str) -> dict[str, Any]:
    if stage_id not in STAGE_ORDER:
        raise ValueError('Giai đoạn này chưa được triển khai.')
    approver = _APPROVERS.get(stage_id)
    if approver is None:
        raise ValueError('Giai đoạn này chưa được triển khai.')
    return approver(folder)
