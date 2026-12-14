import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from studio import production
from studio import projects as P
from studio import production_stages as S
from studio.web_bridge import ClientBridge
from tests.test_production_m5_m7 import _ready_for_m5


def _bridge(folder: Path, factory) -> ClientBridge:
    bridge = ClientBridge.__new__(ClientBridge)
    bridge._window = None
    bridge.project_dir = folder
    bridge._active_lock = threading.RLock()
    bridge._project_locks = {}
    bridge._active_production_ops = set()
    bridge._active_runs = set()
    bridge._factory = lambda: factory
    return bridge


class ProductionVideoSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(P, "root", return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _interrupted_project(self) -> tuple[Path, str]:
        folder = _ready_for_m5(P.create("Sync", "youtube_production", 0))
        shot_id = S.all_shots(production.load(folder))[0]["id"]
        S.begin_storyboard_generation(folder, shot_id)
        from PIL import Image
        image = folder / "assets" / "preparation" / "frame.png"
        image.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (8, 8), "red").save(image)
        S.record_storyboard_version(folder, shot_id, image.relative_to(folder).as_posix())
        S.approve_storyboard(folder)
        S.update_asset(folder, shot_id, {
            "start_frame": {"source": "upload", "path": image.relative_to(folder).as_posix()},
            "final_prompt": "A cinematic shot.",
        })
        S.approve_assets(folder)
        S.prepare_video_job(folder, shot_id)
        state = production._require_state(folder)
        block = state["m7"]["shots"][shot_id]
        block["status"] = "interrupted"
        block["run_id"] = "run_abc"
        production._write(folder, state)
        return folder, shot_id

    def test_sync_downloads_finished_provider_video(self):
        folder, shot_id = self._interrupted_project()
        api = Mock()
        api.get_run.return_value = {
            "id": "run_abc",
            "status": "success",
            "files": {"shot1_video": "video.mp4"},
        }

        def fake_download(run_id, name, dest):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"video")

        api.download.side_effect = fake_download
        bridge = _bridge(folder, api)
        result = bridge.sync_production_videos(str(folder))

        self.assertEqual(result["synced"], 1)
        block = result["production"]["m7"]["shots"][shot_id]
        self.assertEqual(block["status"], "success")
        self.assertTrue((folder / block["output_path"]).is_file())

    def test_sync_marks_provider_failure(self):
        folder, shot_id = self._interrupted_project()
        api = Mock()
        api.get_run.return_value = {"id": "run_abc", "status": "failed", "step": "lỗi"}
        bridge = _bridge(folder, api)
        result = bridge.sync_production_videos(str(folder))

        self.assertEqual(result["synced"], 0)
        self.assertEqual(len(result["failed"]), 1)
        self.assertEqual(
            production.load(folder)["m7"]["shots"][shot_id]["status"], "failed",
        )

    def test_generate_skips_shots_already_recovered(self):
        folder, shot_id = self._interrupted_project()
        api = Mock()
        api.get_run.return_value = {
            "id": "run_abc", "status": "success", "files": {"shot1_video": "v.mp4"},
        }

        def fake_download(run_id, name, dest):
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"video")

        api.download.side_effect = fake_download
        bridge = _bridge(folder, api)
        state = bridge.generate_production_videos(str(folder), [shot_id])
        api.create_run.assert_not_called()
        self.assertEqual(state["m7"]["shots"][shot_id]["status"], "success")


if __name__ == "__main__":
    unittest.main()
