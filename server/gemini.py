from __future__ import annotations

import base64
import binascii
import json
import re
import time
from pathlib import Path
from typing import Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field, ValidationError

import config

MASTER_PROMPT_PATH = Path(__file__).with_name("ai_master_prompt.txt")
API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_INLINE_IMAGE_BYTES = 10 * 1024 * 1024
MAX_INLINE_IMAGE_BASE64_CHARS = 14_000_000


class GeminiError(RuntimeError):
    pass


class GeminiNotConfigured(GeminiError):
    pass


class GeminiAPIError(GeminiError):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class GeminiOutputError(GeminiError):
    pass


class IdeaRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=2000)
    audience: str = Field(default="Người xem phổ thông", max_length=300)
    platform: Literal["youtube", "tiktok", "instagram", "other"] = "youtube"
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"
    duration_seconds: Literal[5, 10] = 5
    shot_count: int = Field(default=5, ge=1, le=10)
    idea_count: int = Field(default=3, ge=2, le=5)


class VideoIdea(BaseModel):
    id: str
    title: str
    hook: str
    synopsis: str
    script: str
    visual_style: str


class IdeasResponse(BaseModel):
    ideas: list[VideoIdea]


class StoryboardRequest(IdeaRequest):
    idea_count: int = Field(default=3, ge=2, le=5)
    selected_idea: VideoIdea
    video_model: str = Field(default="", max_length=100)
    creative_notes: str = Field(default="", max_length=1000)


class ContinuityItem(BaseModel):
    id: str
    kind: str
    name: str
    description: str


class ReferenceAsset(BaseModel):
    id: str
    kind: str
    name: str
    description: str
    search_queries: list[str]
    image_prompt: str


class StoryboardShot(BaseModel):
    id: str
    summary: str
    action: str
    camera: str
    location: str
    asset_ids: list[str]
    start_frame_prompt: str
    end_frame_prompt: str
    video_prompt: str
    previous_shot_id: str


class StoryboardResponse(BaseModel):
    title: str
    logline: str
    continuity_bible: list[ContinuityItem]
    assets: list[ReferenceAsset]
    shots: list[StoryboardShot]


class ProductionConceptRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=2000)
    script_description: str = Field(default="", max_length=5000)
    target_duration: str = Field(default="", max_length=100)
    language: str = Field(default="", max_length=100)
    target_audience: str = Field(default="", max_length=500)
    storytelling_style: str = Field(default="", max_length=500)
    tone: str = Field(default="", max_length=500)
    additional_requirements: str = Field(default="", max_length=5000)
    concept_count: int = Field(default=3, ge=2, le=6)


class ProductionConcept(BaseModel):
    id: str
    title: str
    core_idea: str
    angle: str
    key_message: str
    viewer_appeal: str
    storytelling_style: str
    content_structure: str
    estimated_duration: str
    reason: str


class ProductionConceptsResponse(BaseModel):
    concepts: list[ProductionConcept]


class ProductionScriptRequest(ProductionConceptRequest):
    concept_count: int = Field(default=3, ge=2, le=6)
    selected_concept: ProductionConcept


class ProductionScriptSection(BaseModel):
    id: str
    title: str
    kind: str
    narration: str
    objective: str
    word_count: int = Field(ge=0)
    estimated_reading_seconds: int = Field(ge=0)
    content_notes: str
    order: int = Field(ge=0)


class ProductionScriptResponse(BaseModel):
    sections: list[ProductionScriptSection]


class ProductionScriptOptimizeRequest(ProductionScriptRequest):
    sections: list[ProductionScriptSection] = Field(min_length=1, max_length=40)


class ProductionScriptEditRequest(ProductionScriptRequest):
    sections: list[ProductionScriptSection] = Field(min_length=1, max_length=40)
    target_section_id: str = Field(min_length=1, max_length=100)
    operation: Literal[
        "rewrite", "expand", "shorten", "tone", "engage", "natural",
        "audience", "add_information", "remove_unnecessary", "custom",
    ]
    custom_instruction: str = Field(default="", max_length=2000)
    selected_text: str = Field(default="", max_length=10000)


class ProductionScriptEditResponse(BaseModel):
    replacement: str = Field(min_length=1)


class ProductionReferenceImageRequest(BaseModel):
    reference_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=500)
    mime_type: Literal["image/jpeg", "image/png", "image/webp"]
    image_base64: str = Field(min_length=8, max_length=MAX_INLINE_IMAGE_BASE64_CHARS)
    project_setup: dict = Field(default_factory=dict)
    selected_concept: dict = Field(default_factory=dict)
    script_sections: list[dict] = Field(default_factory=list, max_length=40)


class ProductionObservationCategory(BaseModel):
    observable: list[str]
    inferred: list[str]
    recommendations: list[str]


class ProductionReferenceAnalysisResponse(BaseModel):
    summary: str
    character: ProductionObservationCategory
    environment: ProductionObservationCategory
    visual_style: ProductionObservationCategory
    narrative_illustration: ProductionObservationCategory


class ProductionReferenceSynthesisRequest(BaseModel):
    analyses: list[dict] = Field(min_length=1, max_length=100)
    priorities: dict[str, list[str]]
    project_setup: dict = Field(default_factory=dict)
    selected_concept: dict = Field(default_factory=dict)
    script_sections: list[dict] = Field(default_factory=list, max_length=40)


class ProductionImageSpecificTrait(BaseModel):
    reference_id: str
    traits: list[str]


class ProductionConflictingTrait(BaseModel):
    description: str
    reference_ids: list[str]


class ProductionReferenceSynthesisResponse(BaseModel):
    common_traits: list[str]
    image_specific_traits: list[ProductionImageSpecificTrait]
    compatible_traits: list[str]
    conflicting_traits: list[ProductionConflictingTrait]
    do_not_combine: list[str]
    recommendations: list[str]


class ProductionBibleRequest(BaseModel):
    project_setup: dict = Field(default_factory=dict)
    selected_concept: dict = Field(default_factory=dict)
    script_sections: list[dict] = Field(default_factory=list, max_length=40)
    reference_analyses: list[dict] = Field(default_factory=list, max_length=100)
    synthesis: dict = Field(default_factory=dict)
    priorities: dict[str, list[str]] = Field(default_factory=dict)
    existing_content: dict = Field(default_factory=dict)


class ProductionBibleItemRequest(ProductionBibleRequest):
    item: dict


class ProductionCharacter(BaseModel):
    id: str
    name: str
    role: str
    appearance: str
    body_proportions: str
    face: str
    wardrobe: str
    colors: list[str]
    recognition_features: str
    expressions: str
    art_style: str
    image_prompt: str
    negative_prompt: str
    reference_image_ids: list[str]
    approved: bool = False


class ProductionCharactersResponse(BaseModel):
    items: list[ProductionCharacter]


class ProductionEnvironment(BaseModel):
    id: str
    name: str
    description: str
    environment_type: str
    space: str
    architecture: str
    terrain: str
    objects: list[str]
    lighting: str
    colors: list[str]
    time_of_day: str
    visual_style: str
    environment_prompt: str
    reference_image_ids: list[str]
    approved: bool = False


class ProductionEnvironmentsResponse(BaseModel):
    items: list[ProductionEnvironment]


class ProductionVisualStyleResponse(BaseModel):
    overall_art_direction: str
    art_style: str
    color_palette: list[str]
    lighting: str
    composition: str
    camera_language: str
    texture: str
    rendering_style: str
    character_rendering_rules: str
    environment_rendering_rules: str
    emotional_expression: str
    visual_storytelling: str
    negative_prompt: str
    consistency_rules: list[str]
    master_visual_prompt: str


class ProductionShotPlanShot(BaseModel):
    script_section_id: str | None = None
    script_excerpt: str = ""
    title: str
    description: str
    action: str
    character_ids: list[str] = Field(default_factory=list)
    environment_ids: list[str] = Field(default_factory=list)
    environment: str
    camera_angle: str
    camera_movement: str
    composition: str
    emotion: str
    duration_seconds: int = Field(default=5, ge=1, le=60)
    image_prompt: str
    video_prompt: str


class ProductionShotPlanScene(BaseModel):
    script_section_id: str | None = None
    title: str
    summary: str
    shots: list[ProductionShotPlanShot] = Field(min_length=1, max_length=40)


class ProductionShotPlanResponse(BaseModel):
    scenes: list[ProductionShotPlanScene] = Field(min_length=1, max_length=40)


class ProductionShotPlanRequest(BaseModel):
    project_setup: dict = Field(default_factory=dict)
    selected_concept: dict = Field(default_factory=dict)
    script_sections: list[dict] = Field(default_factory=list, max_length=40)
    bibles: dict = Field(default_factory=dict)


class ProductionShotRegenerateRequest(ProductionShotPlanRequest):
    scene: dict = Field(default_factory=dict)
    shot: dict = Field(default_factory=dict)
    instruction: str = ""


_IDEAS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "ideas": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "title": {"type": "STRING"},
                    "hook": {"type": "STRING"},
                    "synopsis": {"type": "STRING"},
                    "script": {"type": "STRING"},
                    "visual_style": {"type": "STRING"},
                },
                "required": ["id", "title", "hook", "synopsis", "script", "visual_style"],
            },
        },
    },
    "required": ["ideas"],
}

_STORYBOARD_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "logline": {"type": "STRING"},
        "continuity_bible": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "kind": {"type": "STRING"},
                    "name": {"type": "STRING"},
                    "description": {"type": "STRING"},
                },
                "required": ["id", "kind", "name", "description"],
            },
        },
        "assets": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "kind": {"type": "STRING"},
                    "name": {"type": "STRING"},
                    "description": {"type": "STRING"},
                    "search_queries": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "image_prompt": {"type": "STRING"},
                },
                "required": [
                    "id", "kind", "name", "description", "search_queries", "image_prompt",
                ],
            },
        },
        "shots": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "summary": {"type": "STRING"},
                    "action": {"type": "STRING"},
                    "camera": {"type": "STRING"},
                    "location": {"type": "STRING"},
                    "asset_ids": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "start_frame_prompt": {"type": "STRING"},
                    "end_frame_prompt": {"type": "STRING"},
                    "video_prompt": {"type": "STRING"},
                    "previous_shot_id": {"type": "STRING"},
                },
                "required": [
                    "id", "summary", "action", "camera", "location", "asset_ids",
                    "start_frame_prompt", "end_frame_prompt", "video_prompt",
                    "previous_shot_id",
                ],
            },
        },
    },
    "required": ["title", "logline", "continuity_bible", "assets", "shots"],
}

_PRODUCTION_CONCEPTS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "concepts": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "title": {"type": "STRING"},
                    "core_idea": {"type": "STRING"},
                    "angle": {"type": "STRING"},
                    "key_message": {"type": "STRING"},
                    "viewer_appeal": {"type": "STRING"},
                    "storytelling_style": {"type": "STRING"},
                    "content_structure": {"type": "STRING"},
                    "estimated_duration": {"type": "STRING"},
                    "reason": {"type": "STRING"},
                },
                "required": [
                    "id", "title", "core_idea", "angle", "key_message",
                    "viewer_appeal", "storytelling_style", "content_structure",
                    "estimated_duration", "reason",
                ],
            },
        },
    },
    "required": ["concepts"],
}

_PRODUCTION_SCRIPT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "sections": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "title": {"type": "STRING"},
                    "kind": {"type": "STRING"},
                    "narration": {"type": "STRING"},
                    "objective": {"type": "STRING"},
                    "word_count": {"type": "INTEGER"},
                    "estimated_reading_seconds": {"type": "INTEGER"},
                    "content_notes": {"type": "STRING"},
                    "order": {"type": "INTEGER"},
                },
                "required": [
                    "id", "title", "kind", "narration", "objective",
                    "word_count", "estimated_reading_seconds", "content_notes",
                    "order",
                ],
            },
        },
    },
    "required": ["sections"],
}

_PRODUCTION_SCRIPT_EDIT_SCHEMA = {
    "type": "OBJECT",
    "properties": {"replacement": {"type": "STRING"}},
    "required": ["replacement"],
}

_PRODUCTION_REFERENCE_ANALYSIS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        **{
            category: {
                "type": "OBJECT",
                "properties": {
                    field: {"type": "ARRAY", "items": {"type": "STRING"}}
                    for field in ("observable", "inferred", "recommendations")
                },
                "required": ["observable", "inferred", "recommendations"],
            }
            for category in ("character", "environment", "visual_style", "narrative_illustration")
        },
    },
    "required": [
        "summary", "character", "environment", "visual_style", "narrative_illustration",
    ],
}

_PRODUCTION_REFERENCE_SYNTHESIS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "common_traits": {"type": "ARRAY", "items": {"type": "STRING"}},
        "image_specific_traits": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "reference_id": {"type": "STRING"},
                    "traits": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["reference_id", "traits"],
            },
        },
        "compatible_traits": {"type": "ARRAY", "items": {"type": "STRING"}},
        "conflicting_traits": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "description": {"type": "STRING"},
                    "reference_ids": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["description", "reference_ids"],
            },
        },
        "do_not_combine": {"type": "ARRAY", "items": {"type": "STRING"}},
        "recommendations": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": [
        "common_traits", "image_specific_traits", "compatible_traits",
        "conflicting_traits", "do_not_combine", "recommendations",
    ],
}

_PRODUCTION_CHARACTER_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    field: {"type": "ARRAY", "items": {"type": "STRING"}}
                    if field in {"colors", "reference_image_ids"}
                    else {"type": "STRING"}
                    for field in (
                        "id", "name", "role", "appearance", "body_proportions", "face",
                        "wardrobe", "colors", "recognition_features", "expressions",
                        "art_style", "image_prompt", "negative_prompt", "reference_image_ids",
                    )
                },
                "required": [
                    "id", "name", "role", "appearance", "body_proportions", "face",
                    "wardrobe", "colors", "recognition_features", "expressions",
                    "art_style", "image_prompt", "negative_prompt", "reference_image_ids",
                ],
            },
        },
    },
    "required": ["items"],
}

_PRODUCTION_ENVIRONMENT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    field: {"type": "ARRAY", "items": {"type": "STRING"}}
                    if field in {"objects", "colors", "reference_image_ids"}
                    else {"type": "STRING"}
                    for field in (
                        "id", "name", "description", "environment_type", "space",
                        "architecture", "terrain", "objects", "lighting", "colors",
                        "time_of_day", "visual_style", "environment_prompt",
                        "reference_image_ids",
                    )
                },
                "required": [
                    "id", "name", "description", "environment_type", "space",
                    "architecture", "terrain", "objects", "lighting", "colors",
                    "time_of_day", "visual_style", "environment_prompt",
                    "reference_image_ids",
                ],
            },
        },
    },
    "required": ["items"],
}

_PRODUCTION_VISUAL_STYLE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        field: {"type": "ARRAY", "items": {"type": "STRING"}}
        if field in {"color_palette", "consistency_rules"}
        else {"type": "STRING"}
        for field in (
            "overall_art_direction", "art_style", "color_palette", "lighting",
            "composition", "camera_language", "texture", "rendering_style",
            "character_rendering_rules", "environment_rendering_rules",
            "emotional_expression", "visual_storytelling", "negative_prompt",
            "consistency_rules", "master_visual_prompt",
        )
    },
    "required": [
        "overall_art_direction", "art_style", "color_palette", "lighting",
        "composition", "camera_language", "texture", "rendering_style",
        "character_rendering_rules", "environment_rendering_rules",
        "emotional_expression", "visual_storytelling", "negative_prompt",
        "consistency_rules", "master_visual_prompt",
    ],
}

_PRODUCTION_SHOT_PLAN_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "scenes": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "script_section_id": {"type": "STRING"},
                    "title": {"type": "STRING"},
                    "summary": {"type": "STRING"},
                    "shots": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "properties": {
                                "script_section_id": {"type": "STRING"},
                                "script_excerpt": {"type": "STRING"},
                                "title": {"type": "STRING"},
                                "description": {"type": "STRING"},
                                "action": {"type": "STRING"},
                                "character_ids": {
                                    "type": "ARRAY", "items": {"type": "STRING"},
                                },
                                "environment_ids": {
                                    "type": "ARRAY", "items": {"type": "STRING"},
                                },
                                "environment": {"type": "STRING"},
                                "camera_angle": {"type": "STRING"},
                                "camera_movement": {"type": "STRING"},
                                "composition": {"type": "STRING"},
                                "emotion": {"type": "STRING"},
                                "duration_seconds": {"type": "INTEGER"},
                                "image_prompt": {"type": "STRING"},
                                "video_prompt": {"type": "STRING"},
                            },
                            "required": [
                                "script_excerpt", "title", "description", "action",
                                "environment", "camera_angle", "camera_movement",
                                "composition", "emotion", "duration_seconds",
                                "image_prompt", "video_prompt",
                            ],
                        },
                    },
                },
                "required": ["title", "summary", "shots"],
            },
        },
    },
    "required": ["scenes"],
}


def _dump(model: BaseModel) -> dict:
    if hasattr(model, "model_dump"):
        return model.model_dump()
    return model.dict()


def _validate(model_type, data: object):
    try:
        if hasattr(model_type, "model_validate"):
            return model_type.model_validate(data)
        return model_type.parse_obj(data)
    except ValidationError as exc:
        raise GeminiOutputError("Gemini trả dữ liệu không đúng cấu trúc yêu cầu") from exc


def _master_prompt() -> str:
    try:
        return MASTER_PROMPT_PATH.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise GeminiError("Không đọc được file master prompt trên server") from exc


def _request_json(
    user_data: dict,
    schema: dict,
    task_instruction: str,
    image_parts: list[tuple[str, bytes]] | None = None,
) -> dict:
    result, _ = _request_json_with_usage(user_data, schema, task_instruction, image_parts)
    return result


def _request_json_with_usage(
    user_data: dict,
    schema: dict,
    task_instruction: str,
    image_parts: list[tuple[str, bytes]] | None = None,
) -> tuple[dict, dict]:
    api_key = config.GEMINI_API_KEY
    if not api_key:
        raise GeminiNotConfigured("Server chưa cấu hình GEMINI_API_KEY")
    model = config.GEMINI_MODEL
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", model):
        raise GeminiError("GEMINI_MODEL không hợp lệ")

    url = f"{API_ROOT}/{quote(model, safe='')}:generateContent"
    parts = [{"text": json.dumps(user_data, ensure_ascii=False)}]
    for mime_type, image_data in image_parts or []:
        parts.append({
            "inline_data": {
                "mime_type": mime_type,
                "data": base64.b64encode(image_data).decode("ascii"),
            },
        })
    payload = {
        "systemInstruction": {
            "parts": [{"text": _master_prompt() + "\n\n" + task_instruction}],
        },
        "contents": [{
            "role": "user",
            "parts": parts,
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": schema,
        },
    }
    response = None
    last_timeout: httpx.TimeoutException | None = None
    transient = {429, 500, 502, 503, 504}
    waits = (10, 25, 45)
    for attempt in range(4):
        try:
            response = httpx.post(
                url,
                headers={"x-goog-api-key": api_key},
                json=payload,
                timeout=config.GEMINI_TIMEOUT_SEC,
            )
        except httpx.TimeoutException as exc:
            last_timeout = exc
            continue
        except httpx.HTTPError as exc:
            raise GeminiAPIError(502, "Không kết nối được Gemini API") from exc
        if response.status_code in transient and attempt < len(waits):
            time.sleep(waits[attempt])
            continue
        break
    if response is None:
        raise GeminiAPIError(
            504, "Gemini phản hồi quá thời gian chờ",
        ) from last_timeout

    if response.status_code >= 400:
        raise GeminiAPIError(
            response.status_code,
            f"Gemini API trả lỗi HTTP {response.status_code}",
        )
    try:
        body = response.json()
        parts = body["candidates"][0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts).strip()
        result = json.loads(text)
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise GeminiOutputError("Gemini không trả JSON hợp lệ") from exc
    if not isinstance(result, dict):
        raise GeminiOutputError("Gemini trả dữ liệu JSON không đúng dạng object")
    usage_metadata = body.get("usageMetadata") or {}
    usage = {
        "prompt_token_count": usage_metadata.get("promptTokenCount"),
        "candidates_token_count": usage_metadata.get("candidatesTokenCount"),
        "total_token_count": usage_metadata.get("totalTokenCount"),
    }
    return result, usage


def generate_ideas(request: IdeaRequest) -> dict:
    data = _dump(request)
    data["topic"] = data["topic"].strip()
    if not data["topic"]:
        raise ValueError("Chủ đề không được để trống")
    result = _validate(
        IdeasResponse,
        _request_json(
            data,
            _IDEAS_SCHEMA,
            "Đề xuất đúng số lượng ý tưởng được yêu cầu. Mỗi ý tưởng có hook, "
            "tóm tắt, kịch bản lời dẫn/hành động ngắn và phong cách hình ảnh riêng.",
        ),
    )
    if len(result.ideas) != request.idea_count:
        raise GeminiOutputError("Gemini trả số lượng ý tưởng không đúng yêu cầu")
    ids = [idea.id for idea in result.ideas]
    if len(set(ids)) != len(ids) or any(not item.strip() for item in ids):
        raise GeminiOutputError("Gemini trả ID ý tưởng bị trùng hoặc rỗng")
    return _dump(result)


def _asset_reference_errors(storyboard: StoryboardResponse) -> list[str]:
    asset_ids = [asset.id for asset in storyboard.assets]
    errors = []
    if any(not asset_id.strip() for asset_id in asset_ids):
        errors.append("assets có ID rỗng")
    duplicates = sorted({asset_id for asset_id in asset_ids if asset_ids.count(asset_id) > 1})
    if duplicates:
        errors.append("ID asset trùng: " + ", ".join(duplicates))
    known_assets = {asset_id for asset_id in asset_ids if asset_id.strip()}
    for index, shot in enumerate(storyboard.shots, start=1):
        unknown = sorted(set(shot.asset_ids) - known_assets)
        if unknown:
            errors.append(f"Shot {index} tham chiếu ID không có trong assets: {', '.join(unknown)}")
    return errors


def generate_storyboard(request: StoryboardRequest) -> dict:
    data = _dump(request)
    data["topic"] = data["topic"].strip()
    if not data["topic"]:
        raise ValueError("Chủ đề không được để trống")
    result = _validate(
        StoryboardResponse,
        _request_json(
            data,
            _STORYBOARD_SCHEMA,
            "Phân tích ý tưởng đã chọn thành đúng số shot được yêu cầu. "
            "Giữ continuity bible nhất quán. Mỗi shot cần prompt khung đầu, "
            "khung cuối và prompt chuyển động video phù hợp với model video "
            "được cung cấp. Áp dụng creative_notes nếu có. Các shot sau nối "
            "ảnh đầu với ảnh cuối shot trước.",
        ),
    )
    if len(result.shots) != request.shot_count:
        raise GeminiOutputError("Gemini trả số shot không đúng yêu cầu")
    reference_errors = _asset_reference_errors(result)
    if reference_errors:
        result = _validate(
            StoryboardResponse,
            _request_json(
                {
                    "storyboard": _dump(result),
                    "reference_errors": reference_errors,
                    "expected_shot_count": request.shot_count,
                },
                _STORYBOARD_SCHEMA,
                "Sửa storyboard vừa nhận để xử lý chính xác các reference_errors. "
                "Mọi shots[].asset_ids phải tham chiếu đúng một assets[].id có thật; "
                "không dùng continuity_bible[].id làm asset ID. Nếu thiếu asset, "
                "thêm asset vào assets; nếu shot không cần asset thì dùng []. "
                "Giữ nguyên nội dung và số shot nếu không cần sửa. Trả toàn bộ object "
                "storyboard theo JSON Schema.",
            ),
        )
        if len(result.shots) != request.shot_count:
            raise GeminiOutputError("Gemini trả số shot không đúng yêu cầu sau khi sửa asset")
        reference_errors = _asset_reference_errors(result)
        if reference_errors:
            raise GeminiOutputError(
                "Liên kết asset vẫn không hợp lệ sau khi Gemini tự sửa: "
                + "; ".join(reference_errors)
            )

    for index, shot in enumerate(result.shots):
        shot.id = f"shot_{index + 1}"
        shot.previous_shot_id = f"shot_{index}" if index else ""
        if not shot.start_frame_prompt.strip() or not shot.end_frame_prompt.strip():
            raise GeminiOutputError("Gemini thiếu prompt khung hình")
        if not shot.video_prompt.strip():
            raise GeminiOutputError("Gemini thiếu prompt video")
    return _dump(result)


def generate_production_concepts(request: ProductionConceptRequest) -> dict:
    data = _dump(request)
    for key in (
        "topic", "script_description", "target_duration", "language",
        "target_audience", "storytelling_style", "tone", "additional_requirements",
    ):
        data[key] = str(data[key] or "").strip()
    result = _validate(
        ProductionConceptsResponse,
        _request_json(
            data,
            _PRODUCTION_CONCEPTS_SCHEMA,
            "Tạo đúng concept_count concept độc lập cho quy trình AI YouTube Production. "
            "Dựa trên toàn bộ Project Setup. Mỗi concept phải có một góc tiếp cận "
            "khác biệt, thông điệp rõ, sức hấp dẫn người xem, phong cách kể chuyện, "
            "cấu trúc dự kiến, thời lượng và lý do đề xuất. Nội dung concept phải "
            "dùng đúng ngôn ngữ yêu cầu. Trả đầy đủ mọi trường trong schema.",
        ),
    )
    if len(result.concepts) != request.concept_count:
        raise GeminiOutputError("Gemini trả số lượng concept không đúng yêu cầu")
    ids = [concept.id.strip() for concept in result.concepts]
    if len(set(ids)) != len(ids) or any(not item for item in ids):
        raise GeminiOutputError("Gemini trả ID concept bị trùng hoặc rỗng")
    for concept in result.concepts:
        for field in (
            "title", "core_idea", "angle", "key_message", "viewer_appeal",
            "storytelling_style", "content_structure", "estimated_duration", "reason",
        ):
            if not getattr(concept, field).strip():
                raise GeminiOutputError(f"Gemini thiếu trường {field} của concept")
    return _dump(result)


def generate_production_script(request: ProductionScriptRequest) -> dict:
    data = _dump(request)
    for key in (
        "topic", "script_description", "target_duration", "language",
        "target_audience", "storytelling_style", "tone", "additional_requirements",
    ):
        data[key] = str(data[key] or "").strip()
    result = _validate(
        ProductionScriptResponse,
        _request_json(
            data,
            _PRODUCTION_SCRIPT_SCHEMA,
            "Viết kịch bản video YouTube hoàn chỉnh, chi tiết theo đúng ngôn ngữ, "
            "đối tượng, phong cách, giọng điệu và thời lượng mục tiêu. Không viết "
            "thành một đoạn dài. Tạo ít nhất 6 section có kind lần lượt/bao gồm "
            "hook, introduction, main_content, supporting, climax, conclusion; "
            "có thể thêm nhiều supporting và CTA nếu phù hợp. Mỗi section cần lời "
            "dẫn có nội dung thực chất, mục tiêu và ghi chú nội dung. Đánh số order "
            "liên tục bắt đầu từ 0. Trả đúng cấu trúc JSON schema.",
        ),
    )
    if not 6 <= len(result.sections) <= 40:
        raise GeminiOutputError("Gemini cần trả từ 6 đến 40 section cho kịch bản")
    required_kinds = {
        "hook", "introduction", "main_content", "supporting", "climax", "conclusion",
    }
    kinds = {_normalize_section_kind(section.kind) for section in result.sections}
    if not required_kinds.issubset(kinds):
        missing = sorted(required_kinds - kinds)
        raise GeminiOutputError(
            "Gemini thiếu loại section bắt buộc: " + ", ".join(missing)
        )
    ids = [section.id.strip() for section in result.sections]
    if len(set(ids)) != len(ids) or any(not item for item in ids):
        raise GeminiOutputError("Gemini trả ID section bị trùng hoặc rỗng")
    sections = []
    for index, section in enumerate(result.sections):
        if not section.title.strip() or not section.narration.strip():
            raise GeminiOutputError("Gemini trả section thiếu tiêu đề hoặc lời dẫn")
        value = _dump(section)
        value["id"] = f"section_{index + 1}"
        value["kind"] = _normalize_section_kind(section.kind)
        value["order"] = index
        sections.append(value)
    return {"sections": sections}


def optimize_production_script(request: ProductionScriptOptimizeRequest) -> dict:
    data = _dump(request)
    for key in (
        "topic", "script_description", "target_duration", "language",
        "target_audience", "storytelling_style", "tone", "additional_requirements",
    ):
        data[key] = str(data[key] or "").strip()
    result = _validate(
        ProductionScriptResponse,
        _request_json(
            data,
            _PRODUCTION_SCRIPT_SCHEMA,
            "Tối ưu thời lượng toàn kịch bản theo target_duration. Đây là yêu cầu "
            "tường minh từ người dùng. Chỉ điều chỉnh lời dẫn narration; giữ nguyên "
            "số section, id, title, kind, objective, content_notes và thứ tự hiện tại. "
            "Không tự ý bỏ thông tin cốt lõi hoặc thay đổi concept. Dùng ngôn ngữ, "
            "khán giả, phong cách và giọng điệu trong Project Setup. Trả đúng số "
            "section và cấu trúc JSON schema. Kết quả sẽ được người dùng xem trước "
            "và xác nhận riêng, không áp dụng tự động.",
        ),
    )
    if len(result.sections) != len(request.sections):
        raise GeminiOutputError("Gemini thay đổi số section khi tối ưu thời lượng")
    sections = []
    for index, (original, revised) in enumerate(zip(request.sections, result.sections)):
        if not revised.narration.strip():
            raise GeminiOutputError("Gemini trả section rỗng khi tối ưu thời lượng")
        value = _dump(revised)
        value.update({
            "id": original.id,
            "title": original.title,
            "kind": original.kind,
            "objective": original.objective,
            "content_notes": original.content_notes,
            "order": index,
        })
        sections.append(value)
    return {"sections": sections}


def generate_production_script_edit(request: ProductionScriptEditRequest) -> dict:
    section = next(
        (item for item in request.sections if item.id == request.target_section_id),
        None,
    )
    if section is None:
        raise ValueError("Section cần chỉnh sửa không tồn tại trong kịch bản.")
    if request.selected_text and request.selected_text not in section.narration:
        raise ValueError("Đoạn văn bản được chọn không còn nằm trong section.")
    data = {
        "project_setup": {
            "topic": request.topic,
            "language": request.language,
            "target_audience": request.target_audience,
            "storytelling_style": request.storytelling_style,
            "tone": request.tone,
            "target_duration": request.target_duration,
            "additional_requirements": request.additional_requirements,
        },
        "selected_concept": _dump(request.selected_concept),
        "script_context": [_dump(item) for item in request.sections],
        "target_section": _dump(section),
        "operation": request.operation,
        "custom_instruction": request.custom_instruction.strip(),
        "selected_text": request.selected_text,
    }
    result = _validate(
        ProductionScriptEditResponse,
        _request_json(
            data,
            _PRODUCTION_SCRIPT_EDIT_SCHEMA,
            "Chỉnh sửa duy nhất phần được chỉ định. Ngữ cảnh toàn bộ kịch bản chỉ "
            "được dùng để giữ mạch nội dung; tuyệt đối không trả lại hoặc viết lại "
            "section khác. Nếu selected_text không rỗng, replacement chỉ thay thế "
            "đúng đoạn đó, giữ nội dung còn lại của section. Nếu selected_text rỗng, "
            "replacement là toàn bộ lời dẫn mới cho target_section. Thực hiện "
            "operation và custom_instruction (nếu có), giữ đúng ngôn ngữ, khán giả, "
            "concept và giọng điệu. Chỉ trả JSON có trường replacement.",
        ),
    )
    if not result.replacement.strip():
        raise GeminiOutputError("Gemini trả nội dung chỉnh sửa rỗng")
    return _dump(result)


def generate_production_reference_analysis(
    request: ProductionReferenceImageRequest,
) -> dict:
    image_data = _decode_reference_image(request.image_base64, request.mime_type)
    data = _dump(request)
    data.pop("image_base64", None)
    result, usage = _request_json_with_usage(
        data,
        _PRODUCTION_REFERENCE_ANALYSIS_SCHEMA,
        "Phân tích duy nhất ảnh đính kèm. Tách rõ observable (nhìn thấy trực tiếp), "
        "inferred (suy luận, phải nêu mức không chắc chắn) và recommendations (đề xuất "
        "sáng tạo). Phân tích character, environment, visual_style và narrative_illustration. "
        "Không khẳng định thông tin suy luận như sự thật; không tự tạo nhân vật hoặc "
        "bối cảnh không có bằng chứng trong ảnh, Project Setup hoặc kịch bản. Dùng "
        "đúng ngôn ngữ của Project Setup. Trả mọi danh sách rỗng nếu nhóm đó không "
        "hiện diện hoặc không đủ căn cứ.",
        [(request.mime_type, image_data)],
    )
    validated = _validate(ProductionReferenceAnalysisResponse, result)
    if not validated.summary.strip():
        raise GeminiOutputError("Gemini trả phân tích ảnh thiếu tóm tắt")
    return {
        "analysis": _dump(validated),
        "usage": usage,
    }


def _decode_reference_image(image_base64: str, mime_type: str) -> bytes:
    try:
        image_data = base64.b64decode(image_base64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Ảnh tham khảo không phải dữ liệu base64 hợp lệ.") from exc
    if not image_data or len(image_data) > MAX_INLINE_IMAGE_BYTES:
        raise ValueError("Ảnh tham khảo vượt giới hạn 10 MiB hoặc bị rỗng.")
    signatures = {
        "image/jpeg": image_data.startswith(b"\xff\xd8\xff"),
        "image/png": image_data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/webp": (
            len(image_data) >= 12
            and image_data.startswith(b"RIFF")
            and image_data[8:12] == b"WEBP"
        ),
    }
    if not signatures.get(mime_type, False):
        raise ValueError("Định dạng ảnh không khớp MIME type hoặc không được hỗ trợ.")
    return image_data


def synthesize_production_references(
    request: ProductionReferenceSynthesisRequest,
) -> dict:
    reference_ids = [
        str(item.get("reference_id") or "")
        for item in request.analyses
        if isinstance(item, dict)
    ]
    if (
        len(reference_ids) != len(request.analyses)
        or any(not item for item in reference_ids)
        or len(set(reference_ids)) != len(reference_ids)
    ):
        raise ValueError("Danh sách phân tích ảnh có ID bị thiếu hoặc trùng.")
    for group in ("character", "environment", "visual_style"):
        selected = request.priorities.get(group, [])
        if not isinstance(selected, list) or set(selected) - set(reference_ids):
            raise ValueError(f"Ảnh ưu tiên cho nhóm {group} không hợp lệ.")
    raw_result, usage = _request_json_with_usage(
        _dump(request),
        _PRODUCTION_REFERENCE_SYNTHESIS_SCHEMA,
        "Tổng hợp các kết quả phân tích ảnh, không giả định mọi ảnh có cùng phong "
        "cách. Nêu đặc điểm chung, đặc điểm riêng gắn với reference_id, yếu tố "
        "có thể kết hợp, mâu thuẫn và những yếu tố không nên áp dụng chung. Dùng "
        "danh sách priorities của người dùng như tham chiếu ưu tiên theo nhóm; "
        "không xóa bỏ các khác biệt quan trọng. Mỗi image_specific_traits phải "
        "có reference_id và traits; mỗi conflicting_traits phải nêu reference_ids. "
        "Dùng ngôn ngữ trong Project Setup.",
    )
    result = _validate(
        ProductionReferenceSynthesisResponse,
        raw_result,
    )
    known_ids = set(reference_ids)
    for item in result.image_specific_traits:
        if item.reference_id not in known_ids:
            raise GeminiOutputError("Gemini trả đặc điểm riêng không gắn đúng ảnh nguồn")
    for item in result.conflicting_traits:
        if set(item.reference_ids) - known_ids:
            raise GeminiOutputError("Gemini trả mâu thuẫn với ảnh nguồn không hợp lệ")
    return {"synthesis": _dump(result), "usage": usage}


def generate_production_bible(document_id: str, request: ProductionBibleRequest) -> dict:
    configs = {
        "characters": (
            ProductionCharactersResponse,
            _PRODUCTION_CHARACTER_SCHEMA,
            "Tạo Character Bible dạng items. Chỉ đưa vào nhân vật thể hiện trong ảnh "
            "tham khảo hoặc được yêu cầu rõ trong concept/kịch bản; tuyệt đối không "
            "sáng tạo thêm nhân vật. Mỗi mục phải có reference_image_ids đúng với "
            "ảnh nguồn, prompt và negative prompt. Đặt approved=false.",
        ),
        "environments": (
            ProductionEnvironmentsResponse,
            _PRODUCTION_ENVIRONMENT_SCHEMA,
            "Tạo Environment Bible dạng items, chỉ dựa trên ảnh và kịch bản. Mỗi mục "
            "phải có reference_image_ids đúng với ảnh nguồn, prompt tạo bối cảnh và "
            "các trường không gian, kiến trúc, địa hình, đồ vật, ánh sáng, màu sắc, "
            "thời gian và phong cách. Đặt approved=false.",
        ),
        "visual_style": (
            ProductionVisualStyleResponse,
            _PRODUCTION_VISUAL_STYLE_SCHEMA,
            "Tạo Visual Style Bible có cấu trúc đầy đủ, bao gồm Overall Art Direction, "
            "Art Style, Color Palette, Lighting, Composition, Camera Language, Texture, "
            "Rendering Style, quy tắc render nhân vật/môi trường, Emotional Expression, "
            "Visual Storytelling, Negative Prompt, Consistency Rules và Master Visual "
            "Prompt có thể tái sử dụng. Phân biệt đặc điểm chắc chắn với suy luận. "
            "Không gộp các phong cách mâu thuẫn thành một quy tắc.",
        ),
    }
    if document_id not in configs:
        raise ValueError("Loại Visual Bible không hợp lệ.")
    model_type, schema, instruction = configs[document_id]
    data = _dump(request)
    raw_result, usage = _request_json_with_usage(
        data,
        schema,
        instruction + " Chỉ trả dữ liệu đúng JSON schema và dùng ngôn ngữ Project Setup.",
    )
    result = _validate(
        model_type,
        raw_result,
    )
    output = _dump(result)
    reference_ids = {
        str(item.get("reference_id") or "")
        for item in request.reference_analyses
        if isinstance(item, dict)
    }
    entries = output["items"] if document_id in {"characters", "environments"} else []
    seen_ids = set()
    for item in entries:
        if not item["id"].strip() or item["id"] in seen_ids:
            raise GeminiOutputError("Gemini trả ID Visual Bible bị trùng hoặc rỗng")
        seen_ids.add(item["id"])
        if set(item["reference_image_ids"]) - reference_ids:
            raise GeminiOutputError("Visual Bible tham chiếu ảnh không có trong phân tích")
        item["approved"] = False
    if document_id == "visual_style" and not output["master_visual_prompt"].strip():
        raise GeminiOutputError("Gemini thiếu Master Visual Prompt")
    return {"content": output, "usage": usage}


def regenerate_production_bible_item(
    document_id: str,
    request: ProductionBibleItemRequest,
) -> dict:
    configs = {
        "characters": (
            ProductionCharacter,
            _PRODUCTION_CHARACTER_SCHEMA["properties"]["items"]["items"],
            "Chỉnh sửa duy nhất mục Character được cung cấp. Dùng toàn bộ ngữ cảnh "
            "chỉ để giữ nhất quán; không tạo nhân vật mới và không thay đổi mục nào "
            "khác. Giữ nguyên id. Trả reference_image_ids chỉ từ các ảnh phân tích.",
        ),
        "environments": (
            ProductionEnvironment,
            _PRODUCTION_ENVIRONMENT_SCHEMA["properties"]["items"]["items"],
            "Chỉnh sửa duy nhất mục Environment được cung cấp. Dùng toàn bộ ngữ cảnh "
            "chỉ để giữ nhất quán; không tạo bối cảnh mới và không thay đổi mục nào "
            "khác. Giữ nguyên id. Trả reference_image_ids chỉ từ các ảnh phân tích.",
        ),
    }
    if document_id not in configs:
        raise ValueError("Chỉ có thể tạo lại từng Character hoặc Environment.")
    model_type, schema, instruction = configs[document_id]
    data = _dump(request)
    result, usage = _request_json_with_usage(
        data,
        schema,
        instruction + " Chỉ trả JSON schema của một mục, đúng ngôn ngữ Project Setup.",
    )
    item = _dump(_validate(model_type, result))
    item["id"] = str(request.item.get("id") or "")
    item["approved"] = False
    valid_reference_ids = {
        str(image.get("reference_id") or "")
        for image in request.reference_analyses
        if isinstance(image, dict)
    }
    if not item["id"] or set(item["reference_image_ids"]) - valid_reference_ids:
        raise GeminiOutputError("Mục mới tham chiếu ảnh không hợp lệ")
    return {"item": item, "usage": usage}


def _normalize_section_kind(kind: str) -> str:
    value = re.sub(r"[\s-]+", "_", kind.strip().lower())
    aliases = {
        "opening": "hook",
        "hook_opening": "hook",
        "intro": "introduction",
        "main": "main_content",
        "supporting_section": "supporting",
        "key_point": "climax",
        "key_point_climax": "climax",
        "ending": "conclusion",
        "call_to_action": "cta",
        "call_to_action_cta": "cta",
    }
    return aliases.get(value, value)


def generate_production_shot_plan(request: ProductionShotPlanRequest) -> dict:
    data = _dump(request)
    result = _validate(
        ProductionShotPlanResponse,
        _request_json(
            data,
            _PRODUCTION_SHOT_PLAN_SCHEMA,
            "Chuyển kịch bản đã duyệt thành cấu trúc Scene/Shot cho sản xuất video "
            "YouTube. Mỗi Scene gắn với một section kịch bản và chứa nhiều Shot. Mỗi "
            "Shot mô tả nội dung hình ảnh, hành động, nhân vật, bối cảnh, góc máy, "
            "chuyển động camera, bố cục, cảm xúc, thời lượng hợp lý, prompt tạo ảnh và "
            "prompt tạo video. Mỗi Shot là một video độc lập, không bắt buộc nối tiếp "
            "chuyển động từ Shot trước. Chỉ dùng character_ids/environment_ids khớp "
            "với Character Bible và Environment Bible đã cung cấp (nếu có). Giữ liên "
            "kết script_section_id theo id section kịch bản. Không giới hạn tổng số "
            "Shot. Trả đúng cấu trúc JSON schema.",
        ),
    )
    scenes = []
    for scene in result.scenes:
        if not scene.title.strip() or not scene.shots:
            raise GeminiOutputError("Gemini trả Scene thiếu tiêu đề hoặc Shot")
        shots = []
        for shot in scene.shots:
            if not shot.description.strip() or not shot.video_prompt.strip():
                raise GeminiOutputError("Gemini trả Shot thiếu mô tả hoặc prompt video")
            value = _dump(shot)
            value["script_section_id"] = (
                shot.script_section_id or scene.script_section_id or None
            )
            shots.append(value)
        scenes.append({
            "script_section_id": scene.script_section_id,
            "title": scene.title.strip(),
            "summary": scene.summary.strip(),
            "shots": shots,
        })
    return {"scenes": scenes}


def regenerate_production_shot(
    request: ProductionShotRegenerateRequest,
) -> dict:
    data = _dump(request)
    result = _validate(
        ProductionShotPlanResponse,
        _request_json(
            data,
            _PRODUCTION_SHOT_PLAN_SCHEMA,
            "Tạo lại riêng một Shot trong Scene đã cho. Giữ nguyên Scene và các "
            "Shot khác về ý nghĩa; chỉ trả một Scene chứa đúng một Shot mới đã cải "
            "thiện theo instruction (nếu có) và phù hợp Visual Bible, kịch bản và "
            "các Shot lân cận. Mỗi Shot là một video độc lập. Trả đúng cấu trúc "
            "JSON schema.",
        ),
    )
    scene = result.scenes[0]
    if not scene.shots:
        raise GeminiOutputError("Gemini không trả Shot mới")
    return _dump(scene.shots[0])
