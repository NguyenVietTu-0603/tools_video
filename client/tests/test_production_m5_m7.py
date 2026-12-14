import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio import production
from studio import projects as P
from studio import production_stages as S
from tests.test_production_m4 import _GEMINI_SCENES, _ready_for_m4

def _ready_for_m5(folder: Path) -> Path:
    folder = _ready_for_m4(folder)
    S.begin_shot_planning(folder)
    S.record_shot_plan(folder, _GEMINI_SCENES)
    S.approve_shot_plan(folder)
    return folder


def _shot_id(folder: Path) -> str:
    return S.all_shots(production.load(folder))[0]["id"]


def _write_image(folder: Path, name: str = "frame.png") -> str:
    from PIL import Image

    path = folder / "assets" / "preparation" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), "red").save(path)
    return path.relative_to(folder).as_posix()


class ProductionM5toM7Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(P, "root", return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_storyboard_requires_approved_plan_and_all_shots_before_approval(self):
        folder = _ready_for_m5(P.create("M5", "youtube_production", 0))
        shot_id = _shot_id(folder)
        with self.assertRaisesRegex(ValueError, "chưa có ảnh storyboard"):
            S.approve_storyboard(folder)

        S.begin_storyboard_generation(folder, shot_id)
        image = _write_image(folder, "story.png")
        state = S.record_storyboard_version(folder, shot_id, image, prompt="p")
        block = state["m5"]["shots"][shot_id]
        self.assertEqual(block["status"], "ready")
        self.assertEqual(len(block["versions"]), 1)

        approved = S.approve_storyboard(folder)
        self.assertEqual(approved["stage_status"]["storyboard"], "approved")
        self.assertEqual(approved["current_stage"], "asset_preparation")

    def test_storyboard_reuse_as_start_requires_confirmation_and_marks_asset(self):
        folder = _ready_for_m5(P.create("M5 reuse", "youtube_production", 0))
        shot_id = _shot_id(folder)
        S.begin_storyboard_generation(folder, shot_id)
        image = _write_image(folder, "story.png")
        state = S.record_storyboard_version(folder, shot_id, image)
        version_id = state["m5"]["shots"][shot_id]["current_version_id"]
        S.approve_storyboard(folder)

        updated = S.begin_storyboard_reuse_as_start(folder, shot_id, version_id)
        asset = updated["m6"]["shots"][shot_id]
        self.assertEqual(asset["start_frame"]["source"], "storyboard")
        self.assertTrue(asset["start_frame"]["confirmed"])

    def test_asset_validation_and_approval_gate(self):
        folder = _ready_for_m5(P.create("M6", "youtube_production", 0))
        shot_id = _shot_id(folder)
        S.begin_storyboard_generation(folder, shot_id)
        S.record_storyboard_version(folder, shot_id, _write_image(folder, "s.png"))
        S.approve_storyboard(folder)

        with self.assertRaisesRegex(ValueError, "Duyệt Storyboard"):
            S.update_asset(P.create("M6 blocked", "youtube_production", 0), shot_id, {})

        state = S.update_asset(folder, shot_id, {"final_prompt": "A cinematic shot."})
        block = state["m6"]["shots"][shot_id]
        self.assertIn("Thiếu Start Frame.", block["checks"])
        self.assertEqual(block["status"], "needs_review")
        with self.assertRaisesRegex(ValueError, "Asset chưa sẵn sàng"):
            S.approve_assets(folder)

        image = _write_image(folder)
        state = S.update_asset(folder, shot_id, {
            "start_frame": {"source": "upload", "path": image},
            "final_prompt": "A cinematic shot.",
        })
        self.assertEqual(state["m6"]["shots"][shot_id]["status"], "ready")
        approved = S.approve_assets(folder)
        self.assertEqual(approved["stage_status"]["asset_preparation"], "approved")

    def test_video_generation_idempotency_and_recovery(self):
        folder = _ready_for_m5(P.create("M7", "youtube_production", 0))
        shot_id = _shot_id(folder)
        S.begin_storyboard_generation(folder, shot_id)
        S.record_storyboard_version(folder, shot_id, _write_image(folder, "s.png"))
        S.approve_storyboard(folder)
        S.update_asset(folder, shot_id, {
            "start_frame": {"source": "upload", "path": _write_image(folder)},
            "final_prompt": "A cinematic shot.",
        })
        S.approve_assets(folder)

        queued = S.prepare_video_job(folder, shot_id)
        block = queued["m7"]["shots"][shot_id]
        first_key = block["idempotency"]
        self.assertTrue(first_key.startswith("sb-"))
        self.assertEqual(block["status"], "queued")

        S.mark_video_submitted(folder, shot_id, "processing", job_idempotency=first_key)
        S.mark_video_submitted(folder, shot_id, "running", run_id="run_1")
        recovered = S.recover_video_generation(folder)
        self.assertEqual(recovered["m7"]["shots"][shot_id]["status"], "interrupted")

        output_dir = folder / "assets" / "videos"
        output_dir.mkdir(parents=True, exist_ok=True)
        video = output_dir / "shot.mp4"
        video.write_bytes(b"video")
        done = S.record_video_success(
            folder, shot_id, video.relative_to(folder).as_posix(), run_id="run_1",
        )
        self.assertEqual(done["m7"]["shots"][shot_id]["status"], "success")
        self.assertEqual(done["stage_status"]["video_generation"], "waiting_approval")
        approved = S.approve_video_generation(folder)
        self.assertEqual(approved["stage_status"]["video_generation"], "approved")

    def test_video_failure_does_not_overwrite_success(self):
        folder = _ready_for_m5(P.create("M7 fail", "youtube_production", 0))
        shot_id = _shot_id(folder)
        S.begin_storyboard_generation(folder, shot_id)
        S.record_storyboard_version(folder, shot_id, _write_image(folder, "s.png"))
        S.approve_storyboard(folder)
        S.update_asset(folder, shot_id, {
            "start_frame": {"source": "upload", "path": _write_image(folder)},
            "final_prompt": "A shot.",
        })
        S.approve_assets(folder)
        S.prepare_video_job(folder, shot_id)
        output_dir = folder / "assets" / "videos"
        output_dir.mkdir(parents=True, exist_ok=True)
        video = output_dir / "shot.mp4"
        video.write_bytes(b"video")
        S.record_video_success(folder, shot_id, video.relative_to(folder).as_posix())
        final = S.record_video_failure(folder, shot_id, "network")
        self.assertEqual(final["m7"]["shots"][shot_id]["status"], "success")


if __name__ == "__main__":
    unittest.main()
