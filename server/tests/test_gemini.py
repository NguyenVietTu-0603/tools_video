import json
import base64
import unittest
from copy import deepcopy
from unittest.mock import patch

import gemini


def _idea(identifier="idea_1"):
    return {
        "id": identifier,
        "title": "Hành trình hạt cà phê",
        "hook": "Từ quả chín đến tách cà phê.",
        "synopsis": "Một hành trình ngắn qua nông trại và xưởng rang.",
        "script": "Lời dẫn kể về hành trình của hạt cà phê.",
        "visual_style": "Điện ảnh, ấm áp.",
    }


def _shot():
    return {
        "id": "generated_id",
        "summary": "Người nông dân thu hoạch cà phê.",
        "action": "Tay hái quả cà phê chín.",
        "camera": "Cận cảnh, dolly chậm.",
        "location": "Nông trại vùng cao.",
        "asset_ids": ["asset_1"],
        "start_frame_prompt": "Cinematic close-up of ripe coffee cherries.",
        "end_frame_prompt": "A hand places the cherries into a basket.",
        "video_prompt": "The hand gently picks ripe coffee cherries.",
        "previous_shot_id": "wrong_id",
    }


class GeminiAssistantTests(unittest.TestCase):
    def test_request_uses_server_key_and_structured_output(self):
        body = {"ideas": [_idea(), _idea("idea_2"), _idea("idea_3")]}

        class FakeResponse:
            status_code = 200

            def json(self):
                return {
                    "candidates": [{
                        "content": {"parts": [{"text": json.dumps(body)}]},
                    }],
                }

        request = gemini.IdeaRequest(topic="Hành trình hạt cà phê")
        with (
            patch.object(gemini.config, "GEMINI_API_KEY", "server-secret"),
            patch.object(gemini.config, "GEMINI_MODEL", "gemini-test"),
            patch.object(gemini.httpx, "post", return_value=FakeResponse()) as post,
        ):
            result = gemini.generate_ideas(request)

        self.assertEqual(len(result["ideas"]), 3)
        args, kwargs = post.call_args
        self.assertIn("gemini-test:generateContent", args[0])
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], "server-secret")
        self.assertEqual(
            kwargs["json"]["generationConfig"]["responseMimeType"],
            "application/json",
        )
        self.assertIn("responseSchema", kwargs["json"]["generationConfig"])

    def test_reference_analysis_sends_validated_inline_image_and_returns_usage(self):
        image_bytes = b"\x89PNG\r\n\x1a\nsmall-image"
        image_base64 = base64.b64encode(image_bytes).decode("ascii")
        analysis = {
            "summary": "Nhân vật trong bối cảnh.",
            **{
                key: {
                    "observable": ["Chi tiết nhìn thấy."],
                    "inferred": [],
                    "recommendations": [],
                }
                for key in (
                    "character", "environment", "visual_style", "narrative_illustration",
                )
            },
        }

        class FakeResponse:
            status_code = 200

            def json(self):
                return {
                    "candidates": [{
                        "content": {"parts": [{"text": json.dumps(analysis)}]},
                    }],
                    "usageMetadata": {
                        "promptTokenCount": 100,
                        "candidatesTokenCount": 20,
                        "totalTokenCount": 120,
                    },
                }

        request = gemini.ProductionReferenceImageRequest(
            reference_id="ref_1",
            name="reference.png",
            mime_type="image/png",
            image_base64=image_base64,
            project_setup={"topic": "A story"},
        )
        with (
            patch.object(gemini.config, "GEMINI_API_KEY", "server-secret"),
            patch.object(gemini.config, "GEMINI_MODEL", "gemini-test"),
            patch.object(gemini.httpx, "post", return_value=FakeResponse()) as post,
        ):
            result = gemini.generate_production_reference_analysis(request)

        self.assertEqual(result["analysis"]["summary"], analysis["summary"])
        self.assertEqual(result["usage"]["total_token_count"], 120)
        args, kwargs = post.call_args
        self.assertIn("gemini-test:generateContent", args[0])
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], "server-secret")
        parts = kwargs["json"]["contents"][0]["parts"]
        self.assertEqual(json.loads(parts[0]["text"])["reference_id"], "ref_1")
        self.assertEqual(parts[1]["inline_data"]["mime_type"], "image/png")
        self.assertEqual(
            base64.b64decode(parts[1]["inline_data"]["data"]),
            image_bytes,
        )
        self.assertNotIn("image_base64", parts[0]["text"])

    def test_reference_analysis_rejects_bad_base64_and_mime_mismatch_before_request(self):
        invalid_base64 = gemini.ProductionReferenceImageRequest(
            reference_id="ref_1",
            name="reference.png",
            mime_type="image/png",
            image_base64="not-base64!",
        )
        with patch.object(gemini, "_request_json_with_usage") as request:
            with self.assertRaisesRegex(ValueError, "base64"):
                gemini.generate_production_reference_analysis(invalid_base64)
        request.assert_not_called()

        mismatched = invalid_base64.model_copy(update={
            "image_base64": base64.b64encode(b"\xff\xd8\xffjpeg").decode("ascii"),
        })
        with patch.object(gemini, "_request_json_with_usage") as request:
            with self.assertRaisesRegex(ValueError, "MIME"):
                gemini.generate_production_reference_analysis(mismatched)
        request.assert_not_called()

    def test_reference_synthesis_preserves_source_links_and_rejects_unknown_ids(self):
        request = gemini.ProductionReferenceSynthesisRequest(
            analyses=[{"reference_id": "ref_1", "analysis": {"summary": "One"}}],
            priorities={"character": ["ref_1"], "environment": [], "visual_style": []},
        )
        valid = {
            "common_traits": ["cinematic"],
            "image_specific_traits": [{"reference_id": "ref_1", "traits": ["red coat"]}],
            "compatible_traits": ["warm light"],
            "conflicting_traits": [],
            "do_not_combine": [],
            "recommendations": ["keep character silhouette"],
        }
        with patch.object(
            gemini,
            "_request_json_with_usage",
            return_value=(valid, {"total_token_count": 40}),
        ):
            result = gemini.synthesize_production_references(request)
        self.assertEqual(result["synthesis"]["image_specific_traits"][0]["reference_id"], "ref_1")
        self.assertEqual(result["usage"]["total_token_count"], 40)

        invalid = dict(valid, image_specific_traits=[{
            "reference_id": "missing",
            "traits": ["invented"],
        }])
        with patch.object(gemini, "_request_json_with_usage", return_value=(invalid, {})):
            with self.assertRaisesRegex(gemini.GeminiOutputError, "ảnh nguồn"):
                gemini.synthesize_production_references(request)

    def test_character_bible_output_must_reference_analyzed_images(self):
        request = gemini.ProductionBibleRequest(
            reference_analyses=[{"reference_id": "ref_1", "analysis": {}}],
        )
        character = {
            "id": "character_1",
            "name": "Người lữ hành",
            "role": "Nhân vật chính",
            "appearance": "Áo khoác đỏ.",
            "body_proportions": "Tỷ lệ tự nhiên.",
            "face": "Khuôn mặt tròn.",
            "wardrobe": "Áo khoác đỏ.",
            "colors": ["đỏ"],
            "recognition_features": "Áo đỏ.",
            "expressions": "Trầm tư.",
            "art_style": "Minh họa điện ảnh.",
            "image_prompt": "A traveler wearing a red coat.",
            "negative_prompt": "No additional characters.",
            "reference_image_ids": ["ref_1"],
        }
        with patch.object(
            gemini,
            "_request_json_with_usage",
            return_value=({"items": [character]}, {"total_token_count": 50}),
        ):
            result = gemini.generate_production_bible("characters", request)
        self.assertFalse(result["content"]["items"][0]["approved"])
        self.assertEqual(result["content"]["items"][0]["reference_image_ids"], ["ref_1"])
        self.assertEqual(result["usage"]["total_token_count"], 50)

        character["reference_image_ids"] = ["unknown"]
        with patch.object(
            gemini,
            "_request_json_with_usage",
            return_value=({"items": [character]}, {}),
        ):
            with self.assertRaisesRegex(gemini.GeminiOutputError, "ảnh không có"):
                gemini.generate_production_bible("characters", request)

    def test_regenerating_bible_item_returns_only_target_with_unapproved_preview(self):
        item = {
            "id": "character_1",
            "name": "Người lữ hành mới",
            "role": "Nhân vật chính",
            "appearance": "Áo khoác đỏ đậm.",
            "body_proportions": "Tỷ lệ tự nhiên.",
            "face": "Khuôn mặt tròn.",
            "wardrobe": "Áo khoác đỏ đậm.",
            "colors": ["đỏ"],
            "recognition_features": "Áo khoác đỏ.",
            "expressions": "Trầm tư.",
            "art_style": "Minh họa điện ảnh.",
            "image_prompt": "A traveler wearing a dark red coat.",
            "negative_prompt": "No extra characters.",
            "reference_image_ids": ["ref_1"],
        }
        request = gemini.ProductionBibleItemRequest(
            reference_analyses=[{"reference_id": "ref_1", "analysis": {}}],
            item={"id": "character_1", "name": "Old name"},
        )
        with patch.object(
            gemini,
            "_request_json_with_usage",
            return_value=(item, {"total_token_count": 30}),
        ) as generate:
            result = gemini.regenerate_production_bible_item("characters", request)

        self.assertEqual(result["item"]["id"], "character_1")
        self.assertFalse(result["item"]["approved"])
        self.assertEqual(result["item"]["name"], "Người lữ hành mới")
        self.assertEqual(result["usage"]["total_token_count"], 30)
        self.assertEqual(generate.call_args.args[0]["item"]["name"], "Old name")

    def test_idea_count_mismatch_is_rejected(self):
        request = gemini.IdeaRequest(topic="Một chủ đề sáng tạo", idea_count=3)
        with patch.object(
            gemini, "_request_json", return_value={"ideas": [_idea(), _idea("idea_2")]},
        ):
            with self.assertRaises(gemini.GeminiOutputError):
                gemini.generate_ideas(request)

    def test_storyboard_links_shots_and_validates_asset_references(self):
        payload = {
            "title": "Hành trình hạt cà phê",
            "logline": "Một hành trình từ nông trại đến tách cà phê.",
            "continuity_bible": [{
                "id": "coffee", "kind": "product", "name": "Hạt cà phê",
                "description": "Quả cà phê đỏ chín.",
            }],
            "assets": [{
                "id": "asset_1", "kind": "product", "name": "Quả cà phê",
                "description": "Quả cà phê đỏ.", "search_queries": ["ripe coffee cherries"],
                "image_prompt": "Photorealistic ripe coffee cherries.",
            }],
            "shots": [_shot(), _shot()],
        }
        request = gemini.StoryboardRequest(
            topic="Hành trình hạt cà phê",
            selected_idea=_idea(),
            shot_count=2,
        )
        with patch.object(gemini, "_request_json", return_value=payload):
            result = gemini.generate_storyboard(request)

        self.assertEqual(result["shots"][0]["id"], "shot_1")
        self.assertEqual(result["shots"][0]["previous_shot_id"], "")
        self.assertEqual(result["shots"][1]["id"], "shot_2")
        self.assertEqual(result["shots"][1]["previous_shot_id"], "shot_1")

        invalid = deepcopy(payload)
        invalid["shots"][0]["asset_ids"] = ["missing"]
        repaired = deepcopy(payload)
        with patch.object(
            gemini, "_request_json", side_effect=[invalid, repaired],
        ) as generate:
            result = gemini.generate_storyboard(request)

        self.assertEqual(len(generate.call_args_list), 2)
        self.assertEqual(result["shots"][0]["asset_ids"], ["asset_1"])

        with patch.object(
            gemini, "_request_json", side_effect=[invalid, invalid],
        ):
            with self.assertRaisesRegex(gemini.GeminiOutputError, "Shot 1"):
                gemini.generate_storyboard(request)

    @staticmethod
    def _production_concept(identifier="concept_1"):
        return {
            "id": identifier,
            "title": "Hành trình hạt cà phê",
            "core_idea": "Theo chân hạt cà phê từ nông trại đến tách.",
            "angle": "Câu chuyện về lao động phía sau mỗi tách.",
            "key_message": "Mỗi tách cà phê cần nhiều công sức.",
            "viewer_appeal": "Khám phá hành trình quen mà lạ.",
            "storytelling_style": "Tài liệu gần gũi.",
            "content_structure": "Hook, hành trình, kết luận.",
            "estimated_duration": "8 phút",
            "reason": "Chủ đề quen thuộc, giàu chi tiết.",
        }

    @staticmethod
    def _production_sections():
        kinds = [
            "hook", "introduction", "main_content",
            "supporting", "climax", "conclusion",
        ]
        return [
            {
                "id": f"section_{index}",
                "title": f"Phần {index}",
                "kind": kind,
                "narration": f"Lời dẫn cho phần {index}.",
                "objective": f"Mục tiêu {index}.",
                "word_count": 4,
                "estimated_reading_seconds": 4,
                "content_notes": "",
                "order": index - 1,
            }
            for index, kind in enumerate(kinds, start=1)
        ]

    def test_production_concepts_require_complete_distinct_concepts(self):
        request = gemini.ProductionConceptRequest(
            topic="Hành trình cà phê",
            concept_count=2,
            language="Vietnamese",
        )
        with patch.object(
            gemini,
            "_request_json",
            return_value={
                "concepts": [
                    self._production_concept(),
                    self._production_concept("concept_2"),
                ],
            },
        ) as generate:
            result = gemini.generate_production_concepts(request)

        self.assertEqual(len(result["concepts"]), 2)
        self.assertEqual(generate.call_args.args[0]["language"], "Vietnamese")
        with patch.object(
            gemini,
            "_request_json",
            return_value={"concepts": [self._production_concept()]},
        ):
            with self.assertRaisesRegex(gemini.GeminiOutputError, "số lượng concept"):
                gemini.generate_production_concepts(request)

    def test_production_script_requires_structured_sections(self):
        request = gemini.ProductionScriptRequest(
            topic="Hành trình cà phê",
            selected_concept=self._production_concept(),
            language="Vietnamese",
        )
        with patch.object(
            gemini,
            "_request_json",
            return_value={"sections": self._production_sections()},
        ):
            result = gemini.generate_production_script(request)

        self.assertEqual(len(result["sections"]), 6)
        self.assertEqual(result["sections"][0]["kind"], "hook")
        self.assertEqual(result["sections"][0]["order"], 0)
        self.assertEqual(result["sections"][0]["id"], "section_1")

        invalid = self._production_sections()
        invalid[0]["kind"] = "supporting"
        with patch.object(gemini, "_request_json", return_value={"sections": invalid}):
            with self.assertRaisesRegex(gemini.GeminiOutputError, "loại section"):
                gemini.generate_production_script(request)

    def test_production_ai_edit_returns_only_target_section_replacement(self):
        request = gemini.ProductionScriptEditRequest(
            topic="Hành trình cà phê",
            selected_concept=self._production_concept(),
            sections=self._production_sections(),
            target_section_id="section_3",
            operation="rewrite",
            selected_text="Lời dẫn cho phần 3.",
        )
        with patch.object(
            gemini,
            "_request_json",
            return_value={"replacement": "Nội dung viết lại cho đúng đoạn."},
        ) as generate:
            result = gemini.generate_production_script_edit(request)

        self.assertEqual(result, {"replacement": "Nội dung viết lại cho đúng đoạn."})
        user_data = generate.call_args.args[0]
        self.assertEqual(user_data["target_section"]["id"], "section_3")
        self.assertEqual(len(user_data["script_context"]), 6)
        self.assertEqual(user_data["selected_text"], "Lời dẫn cho phần 3.")
        self.assertEqual(set(result), {"replacement"})

        invalid = request.model_copy(update={"selected_text": "Đoạn không tồn tại"})
        with self.assertRaisesRegex(ValueError, "không còn nằm"):
            gemini.generate_production_script_edit(invalid)

    def test_duration_optimization_preserves_section_structure_until_user_applies(self):
        sections = self._production_sections()
        request = gemini.ProductionScriptOptimizeRequest(
            topic="Hành trình cà phê",
            selected_concept=self._production_concept(),
            target_duration="5 phút",
            sections=sections,
        )
        revised = [dict(section, narration=f"Nội dung tối ưu {index}.") for index, section in enumerate(sections)]
        revised[0]["id"] = "model_changed_id"
        revised[0]["title"] = "Tiêu đề model đổi"
        revised[0]["kind"] = "supporting"
        with patch.object(
            gemini,
            "_request_json",
            return_value={"sections": revised},
        ) as generate:
            result = gemini.optimize_production_script(request)

        self.assertEqual(len(result["sections"]), len(sections))
        self.assertEqual(result["sections"][0]["id"], sections[0]["id"])
        self.assertEqual(result["sections"][0]["title"], sections[0]["title"])
        self.assertEqual(result["sections"][0]["kind"], sections[0]["kind"])
        self.assertNotEqual(result["sections"][0]["narration"], sections[0]["narration"])
        self.assertEqual(generate.call_args.args[0]["target_duration"], "5 phút")

        with patch.object(
            gemini,
            "_request_json",
            return_value={"sections": revised[:-1]},
        ):
            with self.assertRaisesRegex(gemini.GeminiOutputError, "số section"):
                gemini.optimize_production_script(request)


if __name__ == "__main__":
    unittest.main()
