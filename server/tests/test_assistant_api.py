import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
import gemini


class AssistantApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app.app)
        app.app.dependency_overrides[app.client_auth] = lambda: {
            "id": 10,
            "providerKeyId": None,
        }

    def tearDown(self):
        app.app.dependency_overrides.clear()
        self.client.close()

    def test_assistant_endpoint_only_requires_active_client_key(self):
        with patch.object(
            app.gemini,
            "generate_ideas",
            return_value={"ideas": [{"id": "idea_1"}]},
        ):
            response = self.client.post(
                "/v1/assistant/ideas",
                headers={"Authorization": "Bearer client-key"},
                json={"topic": "Một chủ đề sáng tạo"},
            )

        self.assertEqual(response.status_code, 200)

    def test_unconfigured_gemini_returns_actionable_service_error(self):
        with patch.object(
            app.gemini,
            "generate_ideas",
            side_effect=gemini.GeminiNotConfigured("Server chưa cấu hình GEMINI_API_KEY"),
        ):
            response = self.client.post(
                "/v1/assistant/ideas",
                headers={"Authorization": "Bearer client-key"},
                json={"topic": "Một chủ đề sáng tạo"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertIn("GEMINI_API_KEY", response.json()["detail"])

    def test_storyboard_endpoint_rejects_invalid_shot_count(self):
        response = self.client.post(
            "/v1/assistant/storyboard",
            headers={"Authorization": "Bearer client-key"},
            json={
                "topic": "Một chủ đề sáng tạo",
                "shot_count": 11,
                "selected_idea": {
                    "id": "idea_1",
                    "title": "Ý tưởng",
                    "hook": "Hook",
                    "synopsis": "Tóm tắt",
                    "script": "Kịch bản",
                    "visual_style": "Điện ảnh",
                },
            },
        )

        self.assertEqual(response.status_code, 422)

    def test_production_concepts_endpoint_uses_existing_client_auth(self):
        concepts = [{
            "id": "concept_1",
            "title": "Hành trình cà phê",
            "core_idea": "Theo chân hạt cà phê.",
            "angle": "Câu chuyện về lao động.",
            "key_message": "Mỗi tách cà phê cần công sức.",
            "viewer_appeal": "Một hành trình quen mà lạ.",
            "storytelling_style": "Tài liệu.",
            "content_structure": "Hook, thân bài, kết luận.",
            "estimated_duration": "8 phút",
            "reason": "Giàu chi tiết trực quan.",
        }]
        with patch.object(
            app.gemini,
            "generate_production_concepts",
            return_value={"concepts": concepts},
        ) as generate:
            response = self.client.post(
                "/v1/assistant/production/concepts",
                headers={"Authorization": "Bearer client-key"},
                json={
                    "topic": "Hành trình hạt cà phê",
                    "language": "Vietnamese",
                    "concept_count": 2,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(generate.call_args.args[0].concept_count, 2)

    def test_production_script_gemini_error_is_reported_without_success_fallback(self):
        with patch.object(
            app.gemini,
            "generate_production_script",
            side_effect=gemini.GeminiAPIError(504, "Gemini phản hồi quá thời gian chờ"),
        ):
            response = self.client.post(
                "/v1/assistant/production/script",
                headers={"Authorization": "Bearer client-key"},
                json={
                    "topic": "Một chủ đề sáng tạo",
                    "selected_concept": {
                        "id": "concept_1",
                        "title": "Concept",
                        "core_idea": "Ý tưởng",
                        "angle": "Góc tiếp cận",
                        "key_message": "Thông điệp",
                        "viewer_appeal": "Điểm hấp dẫn",
                        "storytelling_style": "Tài liệu",
                        "content_structure": "Mở thân kết",
                        "estimated_duration": "8 phút",
                        "reason": "Lý do đề xuất",
                    },
                },
            )

        self.assertEqual(response.status_code, 504)
        self.assertIn("quá thời gian", response.json()["detail"])

    def test_production_reference_analysis_endpoint_removed(self):
        body = {
            "reference_id": "ref_1",
            "name": "reference.png",
            "mime_type": "image/png",
            "image_base64": "iVBORw0KGgpzbWFsbC1pbWFnZQ==",
        }
        response = self.client.post(
            "/v1/assistant/production/reference/analyze",
            headers={"Authorization": "Bearer client-key"},
            json=body,
        )
        self.assertEqual(response.status_code, 410)
        self.assertIn("loại bỏ", response.json()["detail"])

    def test_visual_bible_generation_endpoint_rejects_unknown_document(self):
        response = self.client.post(
            "/v1/assistant/production/bible/unknown/generate",
            headers={"Authorization": "Bearer client-key"},
            json={},
        )

        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
