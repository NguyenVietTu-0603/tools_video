import tempfile
import unittest
import base64
import io
import json
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

from studio import production
from studio import projects as P
from studio.job import load_job
from studio.web_bridge import ClientBridge


class ProductionProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.root_patch = patch.object(P, "root", return_value=self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

    def test_create_production_project_keeps_execution_job_separate(self):
        folder = P.create("YouTube project", "youtube_production", 0)

        self.assertIsNone(load_job(folder))
        state = production.load(folder)
        self.assertEqual(state["schema_version"], production.SCHEMA_VERSION)
        self.assertEqual(state["project_name"], "YouTube project")
        self.assertEqual(state["current_stage"], "setup")
        self.assertEqual(state["stage_status"]["setup"], "not_started")

    def test_setup_must_be_saved_and_approved_before_next_stage(self):
        folder = P.create("Approval test", "youtube_production", 0)
        with self.assertRaisesRegex(ValueError, "chủ đề"):
            production.approve_stage(folder, "setup")

        state = production.load(folder)
        inputs = dict(state["inputs"], topic="Ancient civilizations")
        saved = production.save_inputs(folder, inputs)
        self.assertEqual(saved["stage_status"]["setup"], "waiting_approval")

        approved = production.approve_stage(folder, "setup")
        self.assertEqual(approved["stage_status"]["setup"], "approved")
        self.assertEqual(approved["current_stage"], "concept")
        with self.assertRaisesRegex(ValueError, "chưa được triển khai"):
            production.approve_stage(folder, "concept")

    def test_editing_approved_setup_marks_it_for_review_without_dropping_data(self):
        folder = P.create("Revision test", "youtube_production", 0)
        state = production.load(folder)
        production.save_inputs(folder, dict(state["inputs"], topic="A history"))
        production.approve_stage(folder, "setup")

        revised = production.save_inputs(
            folder,
            dict(production.load(folder)["inputs"], topic="A revised history"),
        )

        self.assertEqual(revised["current_stage"], "setup")
        self.assertEqual(revised["stage_status"]["setup"], "needs_revision")
        self.assertEqual(revised["inputs"]["topic"], "A revised history")
        self.assertEqual(production.load(folder), revised)

    def test_reference_images_must_be_project_local(self):
        folder = P.create("Reference test", "youtube_production", 0)
        reference_dir = folder / "assets" / "references"
        reference_dir.mkdir(parents=True)
        (reference_dir / "reference.png").write_bytes(b"image")
        outside = self.root / "outside.png"
        outside.write_bytes(b"image")
        inputs = dict(production.load(folder)["inputs"])

        inputs["reference_images"] = [{
            "id": "inside",
            "name": "reference.png",
            "path": "assets/references/reference.png",
        }]
        saved = production.save_inputs(folder, inputs)
        self.assertEqual(saved["inputs"]["reference_images"][0]["path"], "assets/references/reference.png")

        inputs["reference_images"] = [{
            "id": "outside",
            "name": "outside.png",
            "path": "../outside.png",
        }]
        with self.assertRaisesRegex(ValueError, "không thuộc project"):
            production.save_inputs(folder, inputs)

    def test_reference_analysis_versions_persist_and_cache_by_source_fingerprint(self):
        folder = self._production_ready_for_m3()
        with self.assertRaisesRegex(ValueError, "Duyệt kịch bản"):
            production.begin_reference_analysis(
                P.create("Blocked M3", "youtube_production", 0),
                "missing",
            )

        production.begin_reference_analysis(folder, "reference_1")
        first = production.record_reference_analysis(
            folder,
            "reference_1",
            "fingerprint-1",
            self._analysis_result(),
            {"total_token_count": 123},
        )
        image = first["m3"]["images"]["reference_1"]
        version_id = image["current_analysis_id"]
        self.assertEqual(len(image["analysis_versions"]), 1)
        self.assertEqual(image["analysis_versions"][0]["usage"]["total_token_count"], 123)
        self.assertIsNotNone(production.cached_reference_analysis(
            folder,
            "reference_1",
            "fingerprint-1",
        ))
        self.assertIsNone(production.cached_reference_analysis(
            folder,
            "reference_1",
            "fingerprint-2",
        ))
        self.assertEqual(
            production.snapshot(folder)["m3"]["images"]["reference_1"]["current_analysis_id"],
            version_id,
        )

    def test_reference_change_invalidates_analysis_and_bible_approvals_without_dropping_history(self):
        folder = self._production_ready_for_m3()
        production.begin_reference_analysis(folder, "reference_1")
        production.record_reference_analysis(
            folder,
            "reference_1",
            "fingerprint-1",
            self._analysis_result(),
        )
        production.begin_reference_synthesis(folder)
        production.record_reference_synthesis(
            folder,
            {"common_traits": ["cinematic"]},
            {"character": [], "environment": [], "visual_style": []},
        )
        production.approve_reference_analysis(folder)
        for document_id, content in (
            ("characters", {"items": []}),
            ("environments", {"items": []}),
            ("visual_style", {"master_visual_prompt": "Cinematic look."}),
        ):
            production.save_m3_bible(folder, document_id, content)
        production.submit_m3_bibles_for_approval(folder)
        for document_id in ("characters", "environments", "visual_style"):
            production.approve_m3_bible(folder, document_id)

        inputs = dict(production.load(folder)["inputs"])
        inputs["reference_images"] = []
        revised = production.save_inputs(folder, inputs)

        self.assertEqual(
            revised["m3"]["images"]["reference_1"]["analysis_versions"][0]["id"],
            revised["m3"]["images"]["reference_1"]["current_analysis_id"],
        )
        self.assertIsNone(revised["m3"]["approved_synthesis_id"])
        self.assertEqual(revised["m3"]["bibles"]["visual_style"]["status"], "needs_revision")
        self.assertEqual(revised["stage_status"]["visual_bible"], "needs_revision")

    def test_visual_bible_history_and_approval_gate_are_independent_per_document(self):
        folder = self._production_ready_for_m3()
        production.begin_reference_analysis(folder, "reference_1")
        production.record_reference_analysis(
            folder,
            "reference_1",
            "fingerprint-1",
            self._analysis_result(),
        )
        production.begin_reference_synthesis(folder)
        production.record_reference_synthesis(
            folder,
            {"common_traits": ["cinematic"]},
            {"character": [], "environment": [], "visual_style": []},
        )
        with self.assertRaisesRegex(ValueError, "Duyệt kết quả phân tích"):
            production.begin_m3_bible_generation(folder, "characters")
        production.approve_reference_analysis(folder)

        character = {
            "id": "character_1",
            "name": "Người lữ hành",
            "appearance": "Áo khoác đỏ.",
            "image_prompt": "A traveler wearing a red coat.",
            "approved": False,
        }
        production.save_m3_bible(folder, "characters", {"items": [character]})
        production.save_m3_bible(folder, "environments", {"items": []})
        style_v1 = production.save_m3_bible(
            folder,
            "visual_style",
            {"master_visual_prompt": "Cinematic style version 1."},
        )
        with self.assertRaisesRegex(ValueError, "characters"):
            production.submit_m3_bibles_for_approval(folder)
        character["approved"] = True
        production.save_m3_bible(folder, "characters", {"items": [character]})
        production.submit_m3_bibles_for_approval(folder)
        production.approve_m3_bible(folder, "characters")
        production.approve_m3_bible(folder, "environments")
        approved = production.approve_m3_bible(folder, "visual_style")
        self.assertEqual(approved["m3"]["status"], "approved")

        production.save_m3_bible(
            folder,
            "visual_style",
            {"master_visual_prompt": "Cinematic style version 2."},
        )
        revised = production.snapshot(folder)
        self.assertEqual(revised["m3"]["bibles"]["visual_style"]["status"], "waiting_approval")
        self.assertEqual(len(revised["m3"]["bibles"]["visual_style"]["versions"]), 2)
        restored = production.restore_m3_bible_version(
            folder,
            "visual_style",
            style_v1["m3"]["bibles"]["visual_style"]["current_version_id"],
        )
        self.assertEqual(len(restored["m3"]["bibles"]["visual_style"]["versions"]), 3)
        self.assertEqual(
            restored["m3"]["bibles"]["visual_style"]["current"]["content"]["master_visual_prompt"],
            "Cinematic style version 1.",
        )

    def test_reference_metadata_sync_marks_changed_image_stale_and_recoverable(self):
        folder = self._production_ready_for_m3()
        production.begin_reference_analysis(folder, "reference_1")
        production.record_reference_analysis(
            folder,
            "reference_1",
            "fingerprint-1",
            self._analysis_result(),
        )
        image_path = folder / "assets" / "references" / "reference.png"
        changed_metadata = {
            "id": "reference_1",
            "name": "reference.png",
            "path": "assets/references/reference.png",
            "mime_type": "image/png",
            "size_bytes": image_path.stat().st_size + 1,
            "width": 1,
            "height": 1,
            "modified_ns": image_path.stat().st_mtime_ns + 1,
        }
        stale = production.sync_m3_references(folder, [changed_metadata])
        self.assertTrue(stale["m3"]["images"]["reference_1"]["stale"])
        self.assertIsNone(production.cached_reference_analysis(
            folder,
            "reference_1",
            "fingerprint-1",
        ))
        production.begin_reference_analysis(folder, "reference_1")
        recovered = production.record_reference_analysis(
            folder,
            "reference_1",
            "fingerprint-2",
            self._analysis_result(),
        )
        self.assertFalse(recovered["m3"]["images"]["reference_1"]["stale"])
        self.assertEqual(len(recovered["m3"]["images"]["reference_1"]["analysis_versions"]), 2)

    def test_interrupted_m3_analysis_recovers_as_retryable_without_losing_versions(self):
        folder = self._production_ready_for_m3()
        production.begin_reference_analysis(folder, "reference_1")

        recovered = production.recover_interrupted_operations(folder)

        self.assertEqual(recovered["m3"]["status"], "failed")
        self.assertEqual(recovered["m3"]["images"]["reference_1"]["status"], "failed")
        self.assertEqual(recovered["stage_status"]["reference_analysis"], "failed")
        production.begin_reference_analysis(folder, "reference_1")
        self.assertEqual(
            production.snapshot(folder)["m3"]["images"]["reference_1"]["status"],
            "analyzing",
        )

    def test_editing_approved_script_invalidates_dependent_m3_approval(self):
        folder = self._production_ready_for_m3()
        production.begin_reference_analysis(folder, "reference_1")
        production.record_reference_analysis(
            folder,
            "reference_1",
            "fingerprint-1",
            self._analysis_result(),
        )
        production.begin_reference_synthesis(folder)
        synthesized = production.record_reference_synthesis(
            folder,
            {"common_traits": ["cinematic"]},
            {"character": [], "environment": [], "visual_style": []},
        )
        production.approve_reference_analysis(folder)
        sections = production.snapshot(folder)["script_sections"]
        sections[0]["narration"] = "Lời dẫn đã thay đổi sau khi duyệt."

        updated = production.save_script(folder, sections)

        self.assertEqual(updated["stage_status"]["script"], "needs_revision")
        self.assertEqual(updated["stage_status"]["reference_analysis"], "needs_revision")
        self.assertIsNone(updated["m3"]["approved_synthesis_id"])
        self.assertNotEqual(
            synthesized["m3"]["current_synthesis_id"],
            updated["m3"]["current_synthesis_id"],
        )
        with self.assertRaisesRegex(ValueError, "Duyệt kịch bản"):
            production.begin_reference_synthesis(folder)

        production.submit_script_for_approval(folder)
        production.approve_script(folder)
        production.begin_reference_synthesis(folder)

    def test_bridge_deletes_only_selected_reference_and_retains_analysis_history(self):
        folder = self._production_ready_for_m3()
        production.begin_reference_analysis(folder, "reference_1")
        production.record_reference_analysis(
            folder,
            "reference_1",
            "fingerprint-1",
            self._analysis_result(),
        )
        image_path = folder / "assets" / "references" / "reference.png"
        bridge = ClientBridge(media_server=type("Media", (), {"url_for": lambda _self, _path: ""})())

        updated = bridge.remove_production_reference(str(folder), "reference_1")

        self.assertFalse(image_path.exists())
        self.assertEqual(updated["inputs"]["reference_images"], [])
        self.assertFalse(updated["m3"]["images"]["reference_1"]["active"])
        self.assertEqual(len(updated["m3"]["images"]["reference_1"]["analysis_versions"]), 1)

    def test_bridge_builds_manual_prompt_and_imports_chatgpt_analysis(self):
        image = io.BytesIO()
        Image.new("RGB", (4, 3), color="blue").save(image, format="PNG")
        folder = self._production_ready_for_m3(image.getvalue())
        bridge = ClientBridge(media_server=type("Media", (), {"url_for": lambda _self, _path: ""})())

        built = bridge.build_manual_reference_prompt(str(folder))
        self.assertIn("reference_id=reference_1", built["prompt"])
        self.assertIn("CẤU HÌNH DỰ ÁN", built["prompt"])
        self.assertEqual(built["references"][0]["id"], "reference_1")

        payload = "```json\n" + json.dumps({
            "analyses": [{"reference_id": "reference_1", "analysis": self._analysis_result()}],
        }, ensure_ascii=False) + "\n```"
        updated = bridge.import_manual_reference_analysis(str(folder), payload)
        image_state = updated["m3"]["images"]["reference_1"]
        self.assertEqual(image_state["status"], "analysis_completed")
        self.assertEqual(len(image_state["analysis_versions"]), 1)
        self.assertEqual(
            image_state["analysis_versions"][0]["result"]["summary"],
            "Nhân vật đứng trong một khu rừng.",
        )
        self.assertEqual(updated["stage_status"]["reference_analysis"], "approved")
        self.assertEqual(updated["current_stage"], "visual_bible")

        legacy = bridge.import_manual_reference_analysis(
            str(folder),
            json.dumps({"analyses": [{
                "reference_id": "old_reference_id",
                "analysis": self._analysis_result(),
            }]}),
        )
        self.assertEqual(len(legacy["m3"]["images"]["reference_1"]["analysis_versions"]), 2)

        with self.assertRaisesRegex(ValueError, "Không tìm thấy ảnh tham khảo"):
            bridge.import_manual_reference_analysis(
                str(folder),
                json.dumps({"analyses": [
                    {"reference_id": "x", "analysis": self._analysis_result()},
                    {"reference_id": "y", "analysis": self._analysis_result()},
                ]}),
            )

    def test_bridge_exposes_production_snapshot_and_approval(self):
        bridge = ClientBridge(media_server=type("Media", (), {"url_for": lambda _self, _path: ""})())
        snapshot = bridge.create_project("Bridge YouTube", "youtube_production", 0)

        self.assertIsNone(snapshot["job"])
        self.assertEqual(snapshot["production"]["current_stage"], "setup")
        saved = bridge.save_production_inputs(
            snapshot["currentProject"]["folder"],
            dict(snapshot["production"]["inputs"], topic="A topic for YouTube"),
        )
        approved = bridge.approve_production_stage(
            snapshot["currentProject"]["folder"],
            "setup",
        )

        self.assertEqual(saved["stage_status"]["setup"], "waiting_approval")
        self.assertEqual(approved["current_stage"], "concept")

    def _production_ready_for_script(self):
        folder = P.create("M2 production", "youtube_production", 0)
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
        result = production.record_concepts(folder, [
            {
                "id": "ignored",
                "title": "Từ quả cà phê đến tách",
                "core_idea": "Theo chân hạt cà phê từ nông trại đến bàn ăn.",
                "angle": "Câu chuyện về lao động phía sau mỗi tách cà phê.",
                "key_message": "Mỗi tách cà phê chứa nhiều công sức.",
                "viewer_appeal": "Khám phá một hành trình quen mà lạ.",
                "storytelling_style": "Tài liệu gần gũi",
                "content_structure": "Hook, hành trình, kết luận",
                "estimated_duration": "2 phút",
                "reason": "Chủ đề quen thuộc, dễ tạo kết nối.",
            },
        ])
        concept_id = result["concept_runs"][0]["concepts"][0]["id"]
        selected = production.select_concept(folder, concept_id)
        return folder, selected

    def _production_ready_for_m3(self, image_bytes=b"reference"):
        folder, _ = self._production_ready_for_script()
        production.begin_script_generation(folder)
        production.record_script_generation(folder, self._script_sections())
        production.submit_script_for_approval(folder)
        production.approve_script(folder)
        reference_dir = folder / "assets" / "references"
        reference_dir.mkdir(parents=True, exist_ok=True)
        image_path = reference_dir / "reference.png"
        image_path.write_bytes(image_bytes)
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
            "size_bytes": image_path.stat().st_size,
            "width": 1,
            "height": 1,
            "modified_ns": image_path.stat().st_mtime_ns,
        }])
        return folder

    @staticmethod
    def _analysis_result():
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

    @staticmethod
    def _script_sections():
        kinds = [
            "hook", "introduction", "main_content",
            "supporting", "climax", "conclusion",
        ]
        return [
            {
                "id": f"section_{index}",
                "title": f"Phần {index}",
                "kind": kind,
                "narration": f"Lời dẫn có nội dung cho phần {index}.",
                "objective": f"Mục tiêu phần {index}",
                "word_count": 0,
                "estimated_reading_seconds": 0,
                "content_notes": "",
                "order": index - 1,
            }
            for index, kind in enumerate(kinds, start=1)
        ]

    def test_concept_runs_are_preserved_and_selection_unlocks_script(self):
        folder, state = self._production_ready_for_script()

        self.assertEqual(len(state["concept_runs"]), 1)
        self.assertEqual(state["m2_status"], "script_generation")
        self.assertEqual(state["current_stage"], "script")
        self.assertEqual(state["selected_concept"]["title"], "Từ quả cà phê đến tách")
        self.assertEqual(state["stage_status"]["concept"], "approved")

        production.begin_concept_generation(folder)
        more = production.record_concepts(folder, [
            {
                "id": "ignored_again",
                "title": "Một góc nhìn khác",
                "core_idea": "Khám phá văn hóa cà phê.",
                "angle": "Văn hóa và cộng đồng.",
                "key_message": "Cà phê kết nối cộng đồng.",
                "viewer_appeal": "Góc nhìn xã hội.",
                "storytelling_style": "Phóng sự",
                "content_structure": "Mở, thân, kết",
                "estimated_duration": "2 phút",
                "reason": "Gần gũi với người xem.",
            },
        ])
        self.assertEqual(len(more["concept_runs"]), 2)
        self.assertEqual(more["selected_concept_id"], state["selected_concept_id"])

    def test_setup_revision_keeps_old_concepts_but_blocks_stale_selection(self):
        folder, state = self._production_ready_for_script()
        old_concept_id = state["selected_concept_id"]
        revised_inputs = dict(state["inputs"], topic="Chủ đề đã đổi")
        production.save_inputs(folder, revised_inputs)
        production.approve_stage(folder, "setup")

        with self.assertRaisesRegex(ValueError, "Project Setup đã thay đổi"):
            production.select_concept(folder, old_concept_id)

        persisted = production.snapshot(folder)
        self.assertEqual(len(persisted["concept_runs"]), 1)
        self.assertIsNone(persisted["selected_concept_id"])
        self.assertEqual(persisted["current_stage"], "concept")

    def test_script_generation_versions_and_estimates_structured_sections(self):
        folder, _ = self._production_ready_for_script()
        production.begin_script_generation(folder)
        state = production.record_script_generation(folder, self._script_sections())

        self.assertEqual(len(state["script_sections"]), 6)
        self.assertEqual(state["script_versions"][0]["source"], "ai")
        self.assertEqual(state["script_versions"][0]["number"], 1)
        self.assertEqual(state["m2_status"], "editing")
        self.assertGreater(state["script_summary"]["total_words"], 0)
        self.assertGreater(state["script_summary"]["estimated_seconds"], 0)
        self.assertTrue(state["script_summary"]["is_estimate"])

    def test_section_edit_is_a_delta_and_restore_creates_a_new_version(self):
        folder, _ = self._production_ready_for_script()
        production.begin_script_generation(folder)
        generated = production.record_script_generation(folder, self._script_sections())
        initial_version = generated["script"]["current_version_id"]
        changed = [dict(section) for section in generated["script_sections"]]
        changed[2]["narration"] = "Nội dung mới chỉ cho phần chính."
        saved = production.save_script(folder, changed, note="Sửa phần chính")

        self.assertEqual(len(saved["script_versions"]), 2)
        self.assertEqual(saved["script_versions"][1]["section_id"], "section_3")
        self.assertEqual(len(saved["script_versions"][1]["changes"]), 1)
        old = production.script_version(folder, initial_version)
        comparison = production.compare_script_versions(
            folder,
            initial_version,
            saved["script"]["current_version_id"],
        )
        self.assertEqual(len(comparison["left"]["sections"]), 6)
        self.assertNotEqual(
            comparison["left"]["sections"][2]["narration"],
            comparison["right"]["sections"][2]["narration"],
        )
        self.assertNotEqual(
            old["sections"][2]["narration"],
            saved["script_sections"][2]["narration"],
        )
        restored = production.restore_script_version(folder, initial_version)
        self.assertEqual(restored["script_sections"], old["sections"])
        self.assertEqual(len(restored["script_versions"]), 3)
        self.assertEqual(restored["script_versions"][-1]["source"], "manual")

    def test_section_add_reorder_and_delete_are_saved_as_versions(self):
        folder, _ = self._production_ready_for_script()
        production.begin_script_generation(folder)
        generated = production.record_script_generation(folder, self._script_sections())
        sections = [dict(section) for section in generated["script_sections"]]
        added = dict(sections[0], id="section_extra", title="Bổ sung", kind="supporting")
        added["narration"] = "Nội dung hỗ trợ mới."
        added["order"] = len(sections)
        with_added = production.save_script(folder, [*sections, added])
        self.assertEqual(len(with_added["script_sections"]), 7)
        self.assertEqual(with_added["script_versions"][-1]["section_id"], "section_extra")

        reordered = [dict(section) for section in with_added["script_sections"]]
        reordered[0], reordered[1] = reordered[1], reordered[0]
        reordered = [dict(section, order=index) for index, section in enumerate(reordered)]
        moved = production.save_script(folder, reordered)
        self.assertIn("section_1", moved["script_versions"][-1]["section_ids"])
        self.assertIn("section_2", moved["script_versions"][-1]["section_ids"])

        deleted = [section for section in moved["script_sections"] if section["id"] != "section_extra"]
        final = production.save_script(folder, deleted)
        self.assertEqual(len(final["script_sections"]), 6)
        self.assertIsNone(final["script_versions"][-1]["changes"][0]["after"])

    def test_duration_change_does_not_rewrite_or_version_script(self):
        folder, _ = self._production_ready_for_script()
        production.begin_script_generation(folder)
        generated = production.record_script_generation(folder, self._script_sections())
        sections = generated["script_sections"]
        updated = production.set_script_target_duration(folder, "3 phút")

        self.assertEqual(updated["script"]["target_duration"], "3 phút")
        self.assertEqual(updated["script_sections"], sections)
        self.assertEqual(len(updated["script_versions"]), 1)
        self.assertEqual(updated["script_summary"]["target_seconds"], 180)

    def test_script_approval_is_explicit_and_later_edit_requires_reapproval(self):
        folder, _ = self._production_ready_for_script()
        production.begin_script_generation(folder)
        generated = production.record_script_generation(folder, self._script_sections())
        with self.assertRaisesRegex(ValueError, "Gửi kịch bản"):
            production.approve_script(folder)

        waiting = production.submit_script_for_approval(folder)
        self.assertEqual(waiting["m2_status"], "waiting_script_approval")
        approved = production.approve_script(folder)
        self.assertEqual(approved["m2_status"], "approved")
        self.assertEqual(approved["current_stage"], "script")

        changed = [dict(section) for section in generated["script_sections"]]
        changed[0]["narration"] = "Hook mới cần được duyệt lại."
        revised = production.save_script(folder, changed)
        self.assertEqual(revised["m2_status"], "editing")
        self.assertEqual(revised["stage_status"]["script"], "needs_revision")
        self.assertEqual(revised["current_stage"], "script")

    def test_existing_script_cannot_be_approved_for_a_different_selected_concept(self):
        folder, _ = self._production_ready_for_script()
        production.begin_script_generation(folder)
        production.record_script_generation(folder, self._script_sections())
        production.begin_concept_generation(folder)
        concepts = production.record_concepts(folder, [{
            "id": "ignored",
            "title": "Concept khác",
            "core_idea": "Một cách nhìn khác.",
            "angle": "Góc mới.",
            "key_message": "Thông điệp mới.",
            "viewer_appeal": "Hấp dẫn theo cách khác.",
            "storytelling_style": "Tài liệu",
            "content_structure": "Mở thân kết",
            "estimated_duration": "2 phút",
            "reason": "Bổ sung hướng nội dung.",
        }])
        other_id = concepts["concept_runs"][-1]["concepts"][0]["id"]
        production.select_concept(folder, other_id)

        with self.assertRaisesRegex(ValueError, "theo concept đang chọn"):
            production.submit_script_for_approval(folder)

    def test_saved_script_and_history_recover_from_project_data(self):
        folder, _ = self._production_ready_for_script()
        production.begin_script_generation(folder)
        production.record_script_generation(folder, self._script_sections())
        restarted = production.snapshot(folder)

        self.assertEqual(len(restarted["script_sections"]), 6)
        self.assertEqual(len(restarted["script_versions"]), 1)
        self.assertIsNone(load_job(folder))

    def test_ai_edit_bridge_returns_preview_without_saving_it(self):
        folder, state = self._production_ready_for_script()
        production.begin_script_generation(folder)
        generated = production.record_script_generation(folder, self._script_sections())
        bridge = ClientBridge(media_server=type("Media", (), {"url_for": lambda _self, _path: ""})())
        fake_factory = type(
            "FakeFactory",
            (),
            {"edit_production_script": lambda _self, payload: {
                "replacement": "Bản viết lại của section được chọn.",
            }},
        )()
        with patch.object(bridge, "_production_project_path", return_value=folder):
            with patch.object(bridge, "_factory", return_value=fake_factory):
                result = bridge.edit_production_script_section({
                    "folder": str(folder),
                    "sections": generated["script_sections"],
                    "target_section_id": "section_3",
                    "operation": "rewrite",
                })

        after = production.snapshot(folder)
        self.assertIn("replacement", result)
        self.assertEqual(after["script_sections"], generated["script_sections"])
        self.assertEqual(len(after["script_versions"]), 1)

    def test_duration_optimization_bridge_returns_preview_without_applying(self):
        folder, _ = self._production_ready_for_script()
        production.begin_script_generation(folder)
        generated = production.record_script_generation(folder, self._script_sections())
        production.set_script_target_duration(folder, "1 phút")
        revised = [dict(section) for section in generated["script_sections"]]
        revised[0]["narration"] = "Đề xuất lời dẫn ngắn hơn."
        fake_factory = type(
            "FakeFactory",
            (),
            {"optimize_production_script": lambda _self, payload: {
                "sections": revised,
            }},
        )()
        bridge = ClientBridge(media_server=type("Media", (), {"url_for": lambda _self, _path: ""})())
        with patch.object(bridge, "_production_project_path", return_value=folder):
            with patch.object(bridge, "_factory", return_value=fake_factory):
                result = bridge.optimize_production_script(str(folder))

        self.assertEqual(result["sections"][0]["narration"], "Đề xuất lời dẫn ngắn hơn.")
        self.assertEqual(
            production.snapshot(folder)["script_sections"],
            generated["script_sections"],
        )
        self.assertEqual(len(production.snapshot(folder)["script_versions"]), 1)

    def test_gemini_failure_preserves_previous_concepts_and_marks_retryable(self):
        folder = P.create("Generation error", "youtube_production", 0)
        state = production.load(folder)
        production.save_inputs(folder, dict(state["inputs"], topic="Chủ đề hợp lệ"))
        production.approve_stage(folder, "setup")
        bridge = ClientBridge(media_server=type("Media", (), {"url_for": lambda _self, _path: ""})())
        with patch.object(bridge, "_production_project_path", return_value=folder):
            with patch.object(bridge, "_factory", side_effect=ValueError("Gemini chưa cấu hình")):
                with self.assertRaisesRegex(ValueError, "Gemini chưa cấu hình"):
                    bridge.generate_production_concepts(str(folder), 3)

        failed = production.snapshot(folder)
        self.assertEqual(failed["stage_status"]["concept"], "failed")
        self.assertEqual(failed["m2_status"], "concept_generation")
        self.assertEqual(failed["concept_runs"], [])

    def test_interrupted_generation_is_recovered_as_retryable_after_restart(self):
        folder = P.create("Interrupted generation", "youtube_production", 0)
        state = production.load(folder)
        production.save_inputs(folder, dict(state["inputs"], topic="Chủ đề hợp lệ"))
        production.approve_stage(folder, "setup")
        production.begin_concept_generation(folder)

        recovered = production.recover_interrupted_operations(folder)

        self.assertEqual(recovered["stage_status"]["concept"], "failed")
        self.assertEqual(recovered["m2_status"], "concept_generation")
        self.assertEqual(production.load(folder)["stage_status"]["concept"], "failed")


if __name__ == "__main__":
    unittest.main()
