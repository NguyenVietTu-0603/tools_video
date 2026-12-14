import unittest
from pathlib import Path

from pipeline import _start_for_shot


class StartFrameSelectionTests(unittest.TestCase):
    def test_first_shot_accepts_legacy_start_upload_name(self):
        uploaded = Path("first-start.png")

        self.assertEqual(
            _start_for_shot({"shot1_start": [uploaded]}, {}, 0, None),
            ("keep", [uploaded]),
        )

    def test_later_shot_uses_previous_end_by_default(self):
        previous_end = Path("previous-end.png")

        self.assertEqual(
            _start_for_shot({}, {}, 1, previous_end),
            ("keep", [previous_end]),
        )

    def test_later_shot_ignores_separate_start_images(self):
        previous_end = Path("previous-end.png")
        uploaded = Path("shot-two-start.png")

        self.assertEqual(
            _start_for_shot({"s2_start": [uploaded]}, {}, 1, previous_end),
            ("keep", [previous_end]),
        )

    def test_later_shot_ignores_separate_start_prompt(self):
        previous_end = Path("previous-end.png")

        self.assertEqual(
            _start_for_shot({}, {"mode": "generate", "prompt": "Adjust framing"}, 1, previous_end),
            ("keep", [previous_end]),
        )


if __name__ == "__main__":
    unittest.main()
