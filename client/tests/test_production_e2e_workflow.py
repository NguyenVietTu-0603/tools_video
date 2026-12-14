"""Kiểm thử end-to-end toàn bộ 12 giai đoạn YouTube Production qua ClientBridge."""

import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

from studio import production
from studio import projects as P
from studio import production_stages as S
from studio import settings as Settings
from studio import web_bridge
from studio.web_bridge import ClientBridge
from tests.test_production_m4 import _GEMINI_SCENES


def _write_png(path: Path, color: str = "red") -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), color).save(path)
    return path.name


def _analysis_result() -> dict:
    return {
        "summary": "Nhân vật đứng trong một khu rừng.",
        "character": {
            "observable": ["Áo khoác màu đỏ."],
            "inferred": ["Có thể đang đi bộ."],
            "recommendations": ["Giữ áo đỏ làm điểm nhận diện."],
        },
        "environment": {
            "observable": ["Cây cao và sương mù."],
            "inferred": [],
            "recommendations": [],
        },
        "visual_style": {"observable": [], "inferred": [], "recommendations": []},
        "narrative_illustration": {
            "observable": [], "inferred": [], "recommendations": [],
        },
    }


class ProductionEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(P, "root", return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        settings = patch.object(
            Settings, "load", return_value={"serverUrl": "http://x", "clientKey": "k"},
        )
        settings.start()
        self.addCleanup(settings.stop)

        self.api = Mock()
        self.api.health.return_value = {"ready": True}
        self.api.create_run.return_value = "run_1"
        self.api.wait.return_value = {"status": "success", "providerJobId": "p1"}
        self.api.download.side_effect = self._download
        factory = Mock()
        factory.generate_production_concepts.return_value = {"concepts": [{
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
        }]}
        factory.generate_production_script.return_value = {"sections": [
            {
                "id": f"section_{i}",
                "title": f"Phần {i}",
                "kind": kind,
                "narration": f"Lời dẫn phần {i} đủ dài để đọc.",
                "objective": "",
                "word_count": 8,
                "estimated_reading_seconds": 4,
                "content_notes": "",
                "order": i,
            }
            for i, kind in enumerate([
                "hook", "introduction", "main_content", "supporting", "climax", "conclusion",
            ])
        ]}
        factory.generate_production_bible.return_value = {
            "content": {"items": [], "master_visual_prompt": "Cinematic."},
        }
        factory.generate_production_shot_plan.return_value = {"scenes": _GEMINI_SCENES}
        factory.synthesize_voice.return_value = (b"fake-mp3", {"model_id": "m"})
        self.factory = factory
        factory_patch = patch.object(web_bridge, "Factory", lambda *a, **k: self.api)
        factory_patch.start()
        self.addCleanup(factory_patch.stop)

        self.bridge = ClientBridge(
            media_server=type("Media", (), {"url_for": lambda _self, _path: ""})(),
        )
        self.bridge._factory = lambda: self.factory

    def _download(self, run_id: str, kind: str, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if kind.endswith("video"):
            destination.write_bytes(b"video")
        else:
            destination.write_bytes(b"png")

    def test_full_twelve_stage_workflow(self):
        # 1. Setup
        snapshot = self.bridge.create_project("E2E YouTube", "youtube_production", 0)
        folder = snapshot["currentProject"]["folder"]
        self.bridge.save_production_inputs(folder, dict(
            snapshot["production"]["inputs"],
            topic="Lịch sử cà phê",
            language="Vietnamese",
            target_duration="2 phút",
            target_audience="Người xem phổ thông",
            storytelling_style="documentary",
            tone="gần gũi",
        ))
        state = self.bridge.approve_production_stage(folder, "setup")
        self.assertEqual(state["current_stage"], "concept")

        # 2. Concept
        state = self.bridge.generate_production_concepts(folder)
        concept_id = state["concept_runs"][0]["concepts"][0]["id"]
        state = self.bridge.select_production_concept(folder, concept_id)
        self.assertEqual(state["stage_status"]["concept"], "approved")

        # 3. Script
        state = self.bridge.generate_production_script(folder)
        self.bridge.submit_production_script_for_approval(folder)
        state = self.bridge.approve_production_script(folder)
        self.assertEqual(state["stage_status"]["script"], "approved")

        # 4. Reference Analysis (thủ công)
        reference = Path(folder) / "assets" / "references" / "reference.png"
        _write_png(reference)
        state = self.bridge.save_production_inputs(folder, dict(
            production.load(Path(folder))["inputs"],
            reference_images=[{
                "id": "reference_1",
                "name": "reference.png",
                "path": "assets/references/reference.png",
            }],
        ))
        built = self.bridge.build_manual_reference_prompt(folder)
        self.assertEqual(built["references"][0]["id"], "reference_1")
        payload = "```json\n" + json.dumps({
            "analyses": [{
                "reference_id": "reference_1",
                "analysis": _analysis_result(),
            }],
        }, ensure_ascii=False) + "\n```"
        state = self.bridge.import_manual_reference_analysis(folder, payload)
        self.assertEqual(state["stage_status"]["reference_analysis"], "approved")
        self.assertEqual(state["current_stage"], "visual_bible")

        # 5. Visual Bible
        for document_id in ("characters", "environments", "visual_style"):
            self.bridge.generate_production_bible(folder, document_id)
        self.bridge.submit_production_bibles_for_approval(folder)
        for document_id in ("characters", "environments", "visual_style"):
            state = self.bridge.approve_production_bible(folder, document_id)
        self.assertEqual(state["stage_status"]["visual_bible"], "approved")

        # 6. Scene & Shot Planning
        state = self.bridge.generate_production_shot_plan(folder)
        state = self.bridge.approve_production_stage(folder, "scene_shot_planning")
        self.assertEqual(state["stage_status"]["scene_shot_planning"], "approved")
        shot_id = S.all_shots(production.load(Path(folder)))[0]["id"]

        # 7. Storyboard
        state = self.bridge.generate_storyboard_image(folder, shot_id)
        self.assertEqual(state["m5"]["shots"][shot_id]["status"], "ready")
        state = self.bridge.approve_production_stage(folder, "storyboard")
        self.assertEqual(state["stage_status"]["storyboard"], "approved")

        # 8. Asset Preparation
        start = _write_png(Path(folder) / "assets" / "preparation" / "start.png")
        state = self.bridge.update_production_asset(folder, shot_id, {
            "start_frame": {"source": "upload", "path": f"assets/preparation/{start}"},
            "final_prompt": "A cinematic coffee shot.",
        })
        state = self.bridge.approve_production_stage(folder, "asset_preparation")
        self.assertEqual(state["stage_status"]["asset_preparation"], "approved")

        # 9. Video Generation
        state = self.bridge.generate_production_videos(folder, [shot_id])
        self.assertEqual(state["m7"]["shots"][shot_id]["status"], "success")
        state = self.bridge.approve_production_stage(folder, "video_generation")
        self.assertEqual(state["stage_status"]["video_generation"], "approved")

        # 10. Voice & Audio
        self.bridge.save_voice_settings(folder, {"voice_id": "voice_abc"})
        state = self.bridge.prepare_voice_segments(folder)
        for segment in list(state["m8"]["segments"]):
            self.bridge.generate_voice_segment(folder, segment["id"])
        state = self.bridge.approve_production_stage(folder, "voice_audio")
        self.assertEqual(state["stage_status"]["voice_audio"], "approved")

        # 11. Subtitle & Timeline
        state = self.bridge.build_production_timeline(folder)
        self.assertGreater(state["m9"]["timeline"]["duration_seconds"], 0)
        state = self.bridge.generate_production_subtitles(folder)
        self.assertTrue(state["m9"]["subtitles"])
        state = self.bridge.approve_production_stage(folder, "subtitle_timeline")
        self.assertEqual(state["stage_status"]["subtitle_timeline"], "approved")

        # 12. Export
        state = self.bridge.export_production_bundle(folder, "final")
        destination = state["m10"]["last_export"]["destination"]
        self.assertTrue((Path(folder) / destination / "manifest.json").is_file())
        self.assertTrue(self.bridge.verify_production_export(folder, destination)["ok"])
        state = self.bridge.approve_production_stage(folder, "export")
        self.assertEqual(state["stage_status"]["export"], "approved")
        self.assertEqual(state["current_stage"], "export")


if __name__ == "__main__":
    unittest.main()
