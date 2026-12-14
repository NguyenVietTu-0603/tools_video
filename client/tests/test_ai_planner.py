import tempfile
import unittest
from pathlib import Path

from studio.ai_planner import video_job_from_storyboard
from studio.job import load_job, save_job


class StoryboardImportTests(unittest.TestCase):
    def test_storyboard_maps_prompts_to_transition_video_job(self):
        storyboard = {
            "shots": [
                {
                    "asset_ids": ["asset_character"],
                    "start_frame_prompt": "First start",
                    "end_frame_prompt": "First end",
                    "video_prompt": "First motion",
                },
                {
                    "asset_ids": ["asset_character"],
                    "start_frame_prompt": "Ignored separate start",
                    "end_frame_prompt": "Second end",
                    "video_prompt": "Second motion",
                },
            ],
            "assets": [{
                "id": "asset_character",
                "name": "Nhân vật chính",
                "description": "Áo khoác đỏ, tóc ngắn.",
                "search_queries": ["red jacket short hair character", "cinematic portrait"],
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            job = video_job_from_storyboard(
                storyboard, output, 10, "9:16", "model-x",
            )
            save_job(job, output)
            restored = load_job(output)

        self.assertEqual(restored.shot_count, 2)
        self.assertEqual((restored.duration, restored.aspect, restored.model), ("10s", "9:16", "model-x"))
        self.assertEqual(restored.shots[0].start.mode, "generate")
        self.assertEqual(restored.shots[0].start.prompt, "First start")
        self.assertEqual(restored.shots[0].end.prompt, "First end")
        self.assertEqual(restored.shots[1].start.mode, "keep")
        self.assertEqual(restored.shots[1].start.prompt, "")
        self.assertEqual(restored.shots[1].end.prompt, "Second end")
        self.assertEqual(restored.shots[1].video_prompt, "Second motion")
        for shot in restored.shots:
            suggestion = shot.reference_suggestions[0]
            self.assertEqual(suggestion.name, "Nhân vật chính")
            self.assertEqual(suggestion.search_queries, [
                "red jacket short hair character", "cinematic portrait",
            ])

    def test_rejects_storyboard_exceeding_existing_workflow_limit(self):
        with self.assertRaises(ValueError):
            video_job_from_storyboard(
                {"shots": [{}] * 11},
                Path("project"),
                5,
                "16:9",
                "model-x",
            )


if __name__ == "__main__":
    unittest.main()
