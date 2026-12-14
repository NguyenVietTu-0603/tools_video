import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from studio.job import Job
from studio.window import StudioApp


class ShotPayloadTests(unittest.TestCase):
    def test_append_log_adds_timestamp(self):
        class FakeLogBox:
            def insert(self, position, text):
                self.position = position
                self.text = text

            def see(self, position):
                self.seen = position

        log_box = FakeLogBox()
        StudioApp._append_log(SimpleNamespace(log_box=log_box), "Tạo video")

        self.assertRegex(log_box.text, re.compile(r"^\[\d{2}:\d{2}:\d{2}\] Tạo video\n$"))
        self.assertEqual(log_box.position, "end")
        self.assertEqual(log_box.seen, "end")

    def test_video_catalog_filters_models_by_mode_and_supported_sku(self):
        project = Path("project")
        app = SimpleNamespace(
            project_dir=project,
            job=SimpleNamespace(video_mode="text_to_video"),
        )
        image_only = {"operation": "image-to-video", "tailImage": False}
        text_with_tail = {"operation": "text-to-video", "tailImage": True}
        text_rule = {"operation": "text-to-video", "tailImage": False}

        with patch("studio.window.P.workflow", return_value="single_video"):
            self.assertFalse(StudioApp._rule_supports_video_mode(app, image_only))
            self.assertFalse(StudioApp._rule_supports_video_mode(app, text_with_tail))
            self.assertTrue(StudioApp._rule_supports_video_mode(app, text_rule))

    def test_settings_are_adjusted_to_a_real_catalog_combination(self):
        class FakeCombo:
            def __init__(self, value):
                self.value = value
                self.values = []

            def get(self):
                return self.value

            def set(self, value):
                self.value = value

            def configure(self, *, values):
                self.values = values

        rules = [
            {
                "model": "4.0", "operation": "text-to-video",
                "durationSeconds": 5, "resolution": "720p",
                "aspectRatio": "16:9", "tailImage": False,
            },
            {
                "model": "4.0", "operation": "text-to-video",
                "durationSeconds": 10, "resolution": "1080p",
                "aspectRatio": "9:16", "tailImage": False,
            },
        ]
        job = SimpleNamespace(
            video_mode="text_to_video", duration="", resolution="", aspect="",
        )
        app = SimpleNamespace(
            project_dir=Path("project"),
            job=job,
            catalog={"rules": rules},
            duration=FakeCombo("5s"),
            resolution=FakeCombo("720p"),
            aspect=FakeCombo("1:1"),
        )
        app._rules_for = lambda model: [
            rule for rule in rules
            if rule["model"] == model and StudioApp._rule_supports_video_mode(app, rule)
        ]
        app._sync_settings = lambda: (
            setattr(job, "duration", app.duration.get()),
            setattr(job, "resolution", app.resolution.get()),
            setattr(job, "aspect", app.aspect.get()),
        )

        with patch("studio.window.P.workflow", return_value="single_video"):
            StudioApp._apply_combos_for_model(app, "4.0")
            self.assertEqual(
                (app.duration.get(), app.resolution.get(), app.aspect.get()),
                ("5s", "720p", "16:9"),
            )

            app.duration.set("10s")
            StudioApp._apply_combos_for_model(app, "4.0", prefer="duration")
            self.assertEqual(
                (app.duration.get(), app.resolution.get(), app.aspect.get()),
                ("10s", "1080p", "9:16"),
            )

    def test_only_first_shot_uploads_an_independent_start_image(self):
        job = Job(shot_count=2)
        job.shots[0].start.paths = ["first-start.png"]
        job.shots[1].start.paths = ["second-start.png"]
        job.shots[1].start.prompt = "Ignored for linked start frame"

        config, parts = StudioApp._payload(SimpleNamespace(job=job))

        self.assertEqual(config["shotCount"], 2)
        self.assertEqual(config["shots"][1]["start"], {"mode": "keep", "prompt": ""})
        self.assertEqual(
            parts,
            [("s1_start", Path("first-start.png"))],
        )

    def test_video_modes_upload_only_required_reference_images(self):
        expected_parts = {
            "text_to_video": [],
            "image_to_video": [("s1_start", Path("start.png"))],
            "start_end_to_video": [
                ("s1_start", Path("start.png")),
                ("s1_end", Path("end.png")),
            ],
            "edit_start_end_to_video": [
                ("s1_start", Path("start.png")),
                ("s1_end", Path("end.png")),
            ],
        }
        for mode, parts_expected in expected_parts.items():
            with self.subTest(mode=mode):
                job = Job()
                job.video_mode = mode
                shot = job.shots[0]
                shot.start.paths = ["start.png"]
                shot.start.prompt = "Edit first frame"
                shot.end.paths = ["end.png"]
                shot.end.prompt = "Edit last frame"
                shot.video_prompt = "Video prompt"
                app = SimpleNamespace(job=job, project_dir=Path("project"))
                with patch("studio.window.P.workflow", return_value="single_video"):
                    config, parts = StudioApp._payload(app)

                self.assertEqual(config["videoMode"], mode)
                self.assertEqual(config["shotCount"], 1)
                self.assertEqual(parts, parts_expected)
                self.assertEqual(config["shots"][0]["videoPrompt"], "Video prompt")
                if mode == "edit_start_end_to_video":
                    self.assertEqual(config["shots"][0]["start"]["mode"], "generate")
                    self.assertEqual(config["shots"][0]["start"]["prompt"], "Edit first frame")
                    self.assertEqual(config["shots"][0]["end"]["prompt"], "Edit last frame")
                else:
                    self.assertEqual(config["shots"][0]["start"]["mode"], "keep")
                    self.assertEqual(config["shots"][0]["start"]["prompt"], "")

    def test_parallel_payload_maps_selected_video_to_single_server_shot(self):
        job = Job(shot_count=3)
        job.video_mode = "image_to_video"
        job.shots[2].start.paths = ["third-start.png"]
        job.shots[2].video_prompt = "Third prompt"
        app = SimpleNamespace(job=job, project_dir=Path("project"))
        with patch("studio.window.P.workflow", return_value="batch_video"):
            config, parts = StudioApp._payload(app, [2])

        self.assertEqual(config["shotCount"], 1)
        self.assertEqual(len(config["shots"]), 1)
        self.assertEqual(config["shots"][0]["videoPrompt"], "Third prompt")
        self.assertEqual(parts, [("s1_start", Path("third-start.png"))])

    def test_video_mode_validation_requires_each_mode_input(self):
        job = Job()
        job.shots[0].video_prompt = "Video prompt"
        app = SimpleNamespace(
            job=job, project_dir=Path("project"), catalog_loaded=False,
        )
        with patch("studio.window.P.workflow", return_value="single_video"):
            self.assertIsNone(StudioApp._validate(app))
            job.video_mode = "image_to_video"
            self.assertIn("ảnh tham chiếu đầu", StudioApp._validate(app))
            job.shots[0].start.paths = ["start.png"]
            job.video_mode = "start_end_to_video"
            self.assertIn("ảnh tham chiếu cuối", StudioApp._validate(app))
            job.shots[0].end.paths = ["end.png"]
            job.video_mode = "edit_start_end_to_video"
            self.assertIn("prompt chỉnh ảnh đầu", StudioApp._validate(app))
            job.shots[0].start.prompt = "Edit start"
            self.assertIn("prompt chỉnh ảnh cuối", StudioApp._validate(app))
            job.shots[0].end.prompt = "Edit end"
            self.assertIsNone(StudioApp._validate(app))


if __name__ == "__main__":
    unittest.main()
