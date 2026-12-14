import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pipeline


class FakeStore:
    def __init__(self, directory):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state = {"files": {}, "internalLog": [], "publicLog": []}

    def save(self):
        pass

    def public(self, message):
        self.state["publicLog"].append(message)

    def internal(self, message):
        self.state["internalLog"].append(message)


class SingleVideoPipelineTests(unittest.TestCase):
    def _execute(self, mode, tail_available=None):
        temp = tempfile.TemporaryDirectory()
        store = FakeStore(temp.name)
        cfg = {
            "videoMode": mode,
            "model": "2.6",
            "duration": "5s",
            "aspectRatio": "16:9",
            "resolution": "720p",
            "shots": [{
                "videoPrompt": "A calm ocean",
                "start": {"mode": "keep", "prompt": "Edit start"},
                "end": {"mode": "keep", "prompt": "Edit end"},
            }],
        }
        files = {
            "s1_start": [Path("source-start.png")],
            "s1_end": [Path("source-end.png")],
        }
        materialized = []

        def materialize(_store, frame_mode, _paths, prompt, destination, _label):
            materialized.append((frame_mode, prompt))
            destination.write_bytes(b"frame")

        def pick_rule(wanted, want_tail, want_text=False, strict_model=False):
            use_tail = want_tail if tail_available is None else tail_available
            return wanted, use_tail

        with patch.object(pipeline, "_materialize_frame", side_effect=materialize), \
                patch.object(pipeline, "_pick_video_rule", side_effect=pick_rule), \
                patch.object(pipeline.kling, "upload_path", side_effect=lambda path: Path(path).stem + "-key"), \
                patch.object(pipeline.kling, "quote", return_value={"totalAmount": 1}) as quote, \
                patch.object(pipeline.kling, "create_batch", return_value={"jobs": [{"id": 7}]}) as create_batch, \
                patch.object(pipeline.kling, "wait_job", return_value={"status": "success"}), \
                patch.object(pipeline.kling, "video_url", return_value="video-url"), \
                patch.object(pipeline.kling, "download", side_effect=lambda _url, dest: Path(dest).write_bytes(b"video")):
            if tail_available is False and mode in {"start_end_to_video", "edit_start_end_to_video"}:
                with self.assertRaisesRegex(ValueError, "không hỗ trợ ảnh cuối"):
                    pipeline._execute_single_video(store, cfg, files)
                return temp, materialized, None, None
            pipeline._execute_single_video(store, cfg, files)

        payload = create_batch.call_args.args[0]
        return temp, materialized, payload, quote.call_args.args[0]

    def test_four_video_modes_build_distinct_provider_payloads(self):
        for mode in (
            "text_to_video",
            "image_to_video",
            "start_end_to_video",
            "edit_start_end_to_video",
        ):
            with self.subTest(mode=mode):
                temp, materialized, payload, quote = self._execute(mode)
                self.addCleanup(temp.cleanup)
                if mode == "text_to_video":
                    self.assertTrue(quote.get("textToVideo"))
                    self.assertEqual(quote["imageCount"], 1)
                    self.assertNotIn("textToVideo", payload)
                    self.assertNotIn("imageKeys", payload)
                else:
                    self.assertEqual(quote["imageCount"], 1)
                    self.assertEqual(payload["imageKeys"], ["start-key"])
                if mode in {"start_end_to_video", "edit_start_end_to_video"}:
                    self.assertTrue(quote.get("tailImage"))
                    self.assertEqual(payload["endFrameKey"], "end-key")
                else:
                    self.assertNotIn("endFrameKey", payload)
                if mode == "edit_start_end_to_video":
                    self.assertEqual(
                        materialized,
                        [("generate", "Edit start"), ("generate", "Edit end")],
                    )

    def test_start_end_mode_does_not_fall_back_to_start_image_only(self):
        temp, materialized, payload, _quote = self._execute(
            "start_end_to_video", tail_available=False,
        )
        self.addCleanup(temp.cleanup)
        self.assertIsNone(payload)
        self.assertEqual(materialized, [])

    def test_video_rule_selection_uses_text_flag_and_requires_selected_model(self):
        rules = [{
            "enabled": True,
            "operation": "image-to-video",
            "model": "2.6",
            "durationSeconds": 5,
            "aspectRatio": "*",
            "resolution": "720p",
            "textToVideo": True,
            "tailImage": False,
            "audio": False,
        }]
        wanted = {
            "model": "2.6",
            "durationSeconds": 5,
            "aspectRatio": "16:9",
            "resolution": "720p",
        }
        with patch.object(pipeline.kling, "prices", return_value=rules):
            settings, use_tail = pipeline._pick_video_rule(
                wanted, False, want_text=True, strict_model=True,
            )
            self.assertEqual(settings["model"], "2.6")
            self.assertFalse(use_tail)
            with self.assertRaisesRegex(ValueError, "không hỗ trợ"):
                pipeline._pick_video_rule(
                    dict(wanted, model="unsupported"),
                    False,
                    want_text=True,
                    strict_model=True,
                )
            with self.assertRaisesRegex(ValueError, "Không có mức giá"):
                pipeline._pick_video_rule(
                    dict(wanted, durationSeconds=10),
                    False,
                    want_text=True,
                    strict_model=True,
                )

    def test_fixed_video_fee_replaces_quote_and_is_not_charged_for_image_jobs(self):
        for kind, expected_calls in (("video", 1), ("ảnh khung", 0)):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                store = FakeStore(directory)
                with patch.object(
                    pipeline.kling, "quote", return_value={"totalAmount": 999_999},
                ), patch.object(
                    pipeline.kling, "create_batch", return_value={"jobs": [{"id": 7}]},
                ), patch.object(
                    pipeline.kling, "wait_job", return_value={"status": "success"},
                ), patch.object(
                    pipeline.kling, "record_video_fee",
                ) as record_video_fee:
                    pipeline._run_job_with_retry(
                        store, kind, lambda: ({}, {}), lambda _jid, _dest: None,
                        Path(directory) / "output.mp4",
                    )

                if expected_calls:
                    record_video_fee.assert_called_once_with(300)
                else:
                    record_video_fee.assert_not_called()


if __name__ == "__main__":
    unittest.main()
