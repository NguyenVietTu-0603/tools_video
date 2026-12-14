import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio import projects as P
from studio.job import Job, load_job, save_job


class ProjectShotCountTests(unittest.TestCase):
    def test_create_persists_fixed_shot_count(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(P, "root", return_value=Path(directory)):
                folder = P.create("Test multi shot", "transition_video", 4)

            self.assertEqual(load_job(folder).shot_count, 4)
            metadata = json.loads((folder / "project.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["shot_count"], 4)

    def test_single_video_always_has_one_shot(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(P, "root", return_value=Path(directory)):
                folder = P.create("Test single shot", "single_video", 5)

            self.assertEqual(load_job(folder).shot_count, 1)

    def test_rejects_shot_count_outside_supported_range(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(P, "root", return_value=Path(directory)):
                for count in (0, 11):
                    with self.subTest(count=count):
                        with self.assertRaises(ValueError):
                            P.create("Invalid count", "transition_video", count)

    def test_video_mode_is_persisted_for_single_and_parallel_projects(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(P, "root", return_value=Path(directory)):
                for workflow in ("single_video", "batch_video"):
                    folder = P.create(
                        f"Test {workflow}", workflow, 3, "start_end_to_video",
                    )
                    with self.subTest(workflow=workflow):
                        self.assertEqual(load_job(folder).video_mode, "start_end_to_video")
                        metadata = json.loads(
                            (folder / "project.json").read_text(encoding="utf-8")
                        )
                        self.assertEqual(metadata["video_mode"], "start_end_to_video")

    def test_ai_video_workflow_is_available_for_project_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(P, "root", return_value=Path(directory)):
                folder = P.create("AI planning", "ai_video", 4)

            self.assertIn("ai_video", P.SUPPORTED_WORKFLOWS)
            self.assertEqual(P.workflow(folder), "ai_video")
            self.assertEqual(load_job(folder).shot_count, 4)

    def test_rejects_unknown_video_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(P, "root", return_value=Path(directory)):
                with self.assertRaises(ValueError):
                    P.create("Invalid mode", "single_video", video_mode="unknown")

    def test_parallel_video_run_state_survives_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            job = Job(shot_count=2, video_mode="image_to_video")
            job.shots[1].run_id = "run-2"
            job.shots[1].status = "success"
            save_job(job, Path(directory))

            restored = load_job(Path(directory))

        self.assertEqual(restored.shots[1].run_id, "run-2")
        self.assertEqual(restored.shots[1].status, "success")


if __name__ == "__main__":
    unittest.main()
