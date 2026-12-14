import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from studio import production
from studio import projects as P
from studio import production_stages as S
from studio.web_bridge import ClientBridge
from tests.test_production_m5_m7 import _ready_for_m5, _shot_id, _write_image


def _ready_for_m8(folder: Path) -> Path:
    folder = _ready_for_m5(folder)
    shot_id = _shot_id(folder)
    S.begin_storyboard_generation(folder, shot_id)
    S.record_storyboard_version(folder, shot_id, _write_image(folder, "s.png"))
    S.approve_storyboard(folder)
    S.update_asset(folder, shot_id, {
        "start_frame": {"source": "upload", "path": _write_image(folder)},
        "final_prompt": "A cinematic shot.",
    })
    S.approve_assets(folder)
    S.prepare_video_job(folder, shot_id)
    output_dir = folder / "assets" / "videos"
    output_dir.mkdir(parents=True, exist_ok=True)
    video = output_dir / "shot.mp4"
    video.write_bytes(b"video")
    S.record_video_success(folder, shot_id, video.relative_to(folder).as_posix(), run_id="run_1")
    S.approve_video_generation(folder)
    return folder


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


class ProductionM8toM10Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(P, "root", return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_voice_segments_from_script_and_versions(self):
        folder = _ready_for_m8(P.create("M8", "youtube_production", 0))
        S.voice_settings(folder, {"voice_id": "voice_abc", "settings": {"stability": 0.4}})
        state = S.prepare_voice_segments(folder)
        self.assertEqual(len(state["m8"]["segments"]), 6)
        segment = state["m8"]["segments"][0]
        with self.assertRaisesRegex(ValueError, "Không tìm thấy"):
            S.voice_segment_payload(folder, "missing")

        audio_dir = folder / "assets" / "voice"
        audio_dir.mkdir(parents=True, exist_ok=True)
        audio = audio_dir / "voice.mp3"
        audio.write_bytes(b"audio")
        updated = S.record_voice_segment(
            folder, segment["id"], audio.relative_to(folder).as_posix(),
        )
        block = updated["m8"]["segments"][0]
        self.assertEqual(len(block["versions"]), 1)
        self.assertEqual(block["status"], "ready")

    def test_bridge_generates_voice_audio(self):
        folder = _ready_for_m8(P.create("M8 bridge", "youtube_production", 0))
        S.voice_settings(folder, {"voice_id": "voice_abc"})
        state = S.prepare_voice_segments(folder)
        segment_id = state["m8"]["segments"][0]["id"]
        factory = Mock()
        factory.synthesize_voice.return_value = (b"fake-mp3", {"model_id": "m", "chars": 5})
        bridge = _bridge(folder, factory)
        updated = bridge.generate_voice_segment(str(folder), segment_id)
        self.assertEqual(updated["m8"]["segments"][0]["status"], "ready")

    def test_bridge_marks_failed_when_provider_raises(self):
        folder = _ready_for_m8(P.create("M8 fail", "youtube_production", 0))
        S.voice_settings(folder, {"voice_id": "voice_abc"})
        state = S.prepare_voice_segments(folder)
        segment_id = state["m8"]["segments"][0]["id"]
        factory = Mock()
        factory.synthesize_voice.side_effect = RuntimeError("boom")
        bridge = _bridge(folder, factory)
        with self.assertRaises(RuntimeError):
            bridge.generate_voice_segment(str(folder), segment_id)
        block = production.load(folder)["m8"]["segments"][0]
        self.assertEqual(block["status"], "failed")

    def test_timeline_subtitles_and_export(self):
        folder = _ready_for_m8(P.create("M9", "youtube_production", 0))
        S.voice_settings(folder, {"voice_id": "voice_abc"})
        S.prepare_voice_segments(folder)
        state = S.build_timeline(folder)
        timeline = state["m9"]["timeline"]
        self.assertGreater(timeline["duration_seconds"], 0)
        self.assertEqual(len(timeline["tracks"][0]["items"]), 1)

        state = S.generate_subtitles(folder)
        self.assertTrue(state["m9"]["subtitles"])
        srt = S.subtitles_to_srt(state["m9"]["subtitles"])
        self.assertIn("-->", srt)
        parsed = S.parse_srt(srt)
        self.assertEqual(len(parsed), len(state["m9"]["subtitles"]))
        self.assertAlmostEqual(
            parsed[0]["start_seconds"],
            state["m9"]["subtitles"][0]["start_seconds"],
            places=2,
        )
        with self.assertRaisesRegex(ValueError, "kết thúc"):
            S.update_subtitles(folder, subtitles=[{
                "start_seconds": 5, "end_seconds": 2, "text": "x",
            }])

        with self.assertRaisesRegex(ValueError, "Duyệt Voice & Audio"):
            S.approve_timeline(folder)
        audio_dir = folder / "assets" / "voice"
        audio_dir.mkdir(parents=True, exist_ok=True)
        for segment in production.load(folder)["m8"]["segments"]:
            audio = audio_dir / f"{segment['id']}.mp3"
            audio.write_bytes(b"audio")
            S.record_voice_segment(
                folder, segment["id"], audio.relative_to(folder).as_posix(),
            )
        S.approve_voice_audio(folder)
        S.approve_timeline(folder)

        bridge = _bridge(folder, Mock())
        exported = bridge.export_production_bundle(str(folder), "final")
        entry = exported["m10"]["last_export"]
        destination = entry["destination"]
        self.assertTrue((folder / destination / "timeline.json").is_file())
        self.assertTrue((folder / destination / "subtitles.srt").is_file())
        self.assertTrue((folder / destination / "manifest.json").is_file())
        check = bridge.verify_production_export(str(folder), destination)
        self.assertTrue(check["ok"])

        approved = S.approve_export(folder)
        self.assertEqual(approved["stage_status"]["export"], "approved")

    def test_export_refuses_to_overwrite_existing_bundle(self):
        folder = _ready_for_m8(P.create("M10 dup", "youtube_production", 0))
        S.build_timeline(folder)
        target = folder / "exports" / "export_20260101_000000"
        target.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "đã tồn tại"):
            S.write_export(folder, "exports/export_20260101_000000", {}, [], [])

    def test_update_asset_rejects_image_outside_project(self):
        folder = _ready_for_m8(P.create("M6 safe", "youtube_production", 0))
        shot_id = _shot_id(folder)
        outside = self.root / "outside.png"
        from PIL import Image
        Image.new("RGB", (4, 4), "blue").save(outside)
        with self.assertRaisesRegex(ValueError, "không thuộc project"):
            S.update_asset(folder, shot_id, {
                "start_frame": {"source": "upload", "path": "../outside.png"},
            })


if __name__ == "__main__":
    unittest.main()
