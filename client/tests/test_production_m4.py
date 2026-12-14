import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from studio import production
from studio import projects as P
from studio import production_stages as S
from studio.web_bridge import ClientBridge


def _ready_for_m4(folder: Path) -> Path:
    state = production.load(folder)
    inputs = dict(
        state["inputs"],
        topic="Lịch sử cà phê",
        language="Vietnamese",
        target_duration="2 phút",
        target_audience="Người xem phổ thông",
        storytelling_style="documentary",
        tone="gần gũi",
    )
    production.save_inputs(folder, inputs)
    production.approve_stage(folder, "setup")
    production.begin_concept_generation(folder)
    result = production.record_concepts(folder, [{
        "id": "ignored",
        "title": "Từ quả cà phê đến tách",
        "core_idea": "Theo chân hạt cà phê.",
        "angle": "Câu chuyện lao động.",
        "key_message": "Mỗi tách cà phê chứa nhiều công sức.",
        "viewer_appeal": "Hành trình quen mà lạ.",
        "storytelling_style": "Tài liệu gần gũi",
        "content_structure": "Hook, hành trình, kết luận",
        "estimated_duration": "2 phút",
        "reason": "Chủ đề quen thuộc.",
    }])
    concept_id = result["concept_runs"][0]["concepts"][0]["id"]
    production.select_concept(folder, concept_id)
    production.begin_script_generation(folder)
    production.record_script_generation(folder, [{
        "id": f"section_{i}",
        "title": f"Phần {i}",
        "kind": kind,
        "narration": f"Lời dẫn phần {i} đủ dài để đọc.",
        "objective": "",
        "word_count": 8,
        "estimated_reading_seconds": 4,
        "content_notes": "",
        "order": i,
    } for i, kind in enumerate([
        "hook", "introduction", "main_content", "supporting", "climax", "conclusion",
    ])])
    production.submit_script_for_approval(folder)
    production.approve_script(folder)

    reference_dir = folder / "assets" / "references"
    reference_dir.mkdir(parents=True, exist_ok=True)
    (reference_dir / "reference.png").write_bytes(b"reference")
    state = production.load(folder)
    inputs = dict(state["inputs"])
    inputs["reference_images"] = [{
        "id": "reference_1",
        "name": "reference.png",
        "path": "assets/references/reference.png",
    }]
    production.save_inputs(folder, inputs)
    production.sync_m3_references(folder, [{
        "id": "reference_1",
        "name": "reference.png",
        "path": "assets/references/reference.png",
        "mime_type": "image/png",
        "size_bytes": 9,
        "width": 1,
        "height": 1,
        "modified_ns": 1,
    }])
    production.begin_reference_analysis(folder, "reference_1")
    production.record_reference_analysis(folder, "reference_1", "fp", {
        "summary": "Cảnh rừng.",
        "character": {"observable": [], "inferred": [], "recommendations": []},
        "environment": {"observable": [], "inferred": [], "recommendations": []},
        "visual_style": {"observable": [], "inferred": [], "recommendations": []},
        "narrative_illustration": {"observable": [], "inferred": [], "recommendations": []},
    })
    production.begin_reference_synthesis(folder)
    production.record_reference_synthesis(
        folder, {"common_traits": ["cinematic"]},
        {"character": [], "environment": [], "visual_style": []},
    )
    production.approve_reference_analysis(folder)
    for doc in ("characters", "environments"):
        production.save_m3_bible(folder, doc, {"items": []})
    production.save_m3_bible(folder, "visual_style", {"master_visual_prompt": "Cinematic."})
    production.submit_m3_bibles_for_approval(folder)
    for doc in ("characters", "environments", "visual_style"):
        production.approve_m3_bible(folder, doc)
    return folder


_GEMINI_SCENES = [{
    "script_section_id": "section_0",
    "title": "Mở đầu",
    "summary": "Giới thiệu hạt cà phê.",
    "shots": [{
        "script_section_id": "section_0",
        "script_excerpt": "Lời dẫn phần 0",
        "title": "Cận hạt cà phê",
        "description": "Cận cảnh hạt cà phê trên bàn.",
        "action": "Tay nhấc hạt lên.",
        "environment": "Bàn gỗ",
        "camera_angle": "low angle",
        "camera_movement": "slow push",
        "composition": "center",
        "emotion": "tò mò",
        "duration_seconds": 5,
        "image_prompt": "Macro coffee bean, warm light.",
        "video_prompt": "Slow push in on a coffee bean.",
    }],
}]


class ProductionM4Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(P, "root", return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_shot_planning_records_scenes_and_requires_approval(self):
        folder = _ready_for_m4(P.create("M4 project", "youtube_production", 0))
        not_ready = P.create("M4 blocked", "youtube_production", 0)
        with self.assertRaisesRegex(ValueError, "Duyệt Visual Bible"):
            S.begin_shot_planning(not_ready)

        S.begin_shot_planning(folder)
        state = S.record_shot_plan(folder, _GEMINI_SCENES)
        self.assertEqual(state["stage_status"]["scene_shot_planning"], "waiting_approval")
        self.assertEqual(len(state["m4"]["scenes"]), 1)
        shot = state["m4"]["scenes"][0]["shots"][0]
        self.assertEqual(shot["title"], "Cận hạt cà phê")

        approved = S.approve_shot_plan(folder)
        self.assertEqual(approved["stage_status"]["scene_shot_planning"], "approved")
        self.assertEqual(approved["current_stage"], "storyboard")

    def test_editing_shots_after_approval_marks_revision_without_losing_history(self):
        folder = _ready_for_m4(P.create("M4 edit", "youtube_production", 0))
        S.begin_shot_planning(folder)
        state = S.record_shot_plan(folder, _GEMINI_SCENES)
        S.approve_shot_plan(folder)
        shot_id = state["m4"]["scenes"][0]["shots"][0]["id"]

        updated = S.update_shot(folder, shot_id, {"description": "Mô tả mới"})
        self.assertEqual(
            updated["stage_status"]["scene_shot_planning"], "needs_revision",
        )
        shot = updated["m4"]["scenes"][0]["shots"][0]
        self.assertEqual(shot["description"], "Mô tả mới")
        self.assertEqual(len(shot["versions"]), 2)
        self.assertIsNone(updated["m4"]["approved_scenes_id"])

        restored = S.restore_shot_version(folder, shot_id, shot["versions"][0]["id"])
        self.assertEqual(
            restored["m4"]["scenes"][0]["shots"][0]["description"],
            "Cận cảnh hạt cà phê trên bàn.",
        )

    def test_scene_and_shot_crud(self):
        folder = _ready_for_m4(P.create("M4 crud", "youtube_production", 0))
        S.begin_shot_planning(folder)
        state = S.record_shot_plan(folder, _GEMINI_SCENES)
        scene_id = state["m4"]["scenes"][0]["id"]

        state = S.add_scene(folder, "Scene mới")
        self.assertEqual(len(state["m4"]["scenes"]), 2)
        state = S.add_shot(folder, scene_id)
        self.assertEqual(len(state["m4"]["scenes"][0]["shots"]), 2)
        state = S.duplicate_scene(folder, scene_id)
        self.assertEqual(len(state["m4"]["scenes"]), 3)
        state = S.move_scene(folder, scene_id, 2)
        self.assertEqual(state["m4"]["scenes"][2]["id"], scene_id)
        state = S.delete_scene(folder, scene_id)
        self.assertEqual(len(state["m4"]["scenes"]), 2)

    def test_bridge_generates_shot_plan_with_gemini(self):
        folder = _ready_for_m4(P.create("M4 bridge", "youtube_production", 0))
        factory = Mock()
        factory.generate_production_shot_plan.return_value = {"scenes": _GEMINI_SCENES}
        bridge = ClientBridge.__new__(ClientBridge)
        bridge._window = None
        bridge.project_dir = folder
        bridge._active_lock = __import__("threading").RLock()
        bridge._project_locks = {}
        bridge._active_production_ops = set()
        bridge._active_runs = set()
        bridge._factory = lambda: factory

        state = bridge.generate_production_shot_plan(str(folder))
        self.assertEqual(len(state["m4"]["scenes"]), 1)
        payload = factory.generate_production_shot_plan.call_args.args[0]
        self.assertIn("script_sections", payload)
        self.assertNotIn("reference_images", payload["project_setup"])


if __name__ == "__main__":
    unittest.main()
