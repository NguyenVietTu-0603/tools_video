import tempfile
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from unittest.mock import patch

from studio import projects as P
from studio.job import load_job, save_job
from studio.web_bridge import ClientBridge, MediaServer


class FakeMediaServer:
    def url_for(self, path: Path) -> str:
        return path.as_uri()


class ClientBridgeTests(unittest.TestCase):
    def test_project_creation_and_save_preserve_fixed_workflow_state(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(P, "root", return_value=Path(directory)):
                bridge = ClientBridge(FakeMediaServer())
                snapshot = bridge.create_project(
                    "Bridge test",
                    "transition_video",
                    2,
                )
                job = snapshot["job"]
                job["shots"][0]["video_prompt"] = "Slow camera movement"
                bridge.save_project(job)
                restored = load_job(Path(snapshot["currentProject"]["folder"]))

                self.assertEqual(restored.shot_count, 2)
                self.assertEqual(restored.shots[0].video_prompt, "Slow camera movement")
                with self.assertRaisesRegex(ValueError, "cố định"):
                    job["shot_count"] = 3
                    bridge.save_project(job)

    def test_only_project_assets_or_current_reference_images_can_be_served(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "projects"
            external_image = Path(directory) / "reference.png"
            external_image.write_bytes(b"image")
            with patch.object(P, "root", return_value=root):
                bridge = ClientBridge(FakeMediaServer())
                snapshot = bridge.create_project("Media test", "single_video", 1)

                with self.assertRaisesRegex(ValueError, "không thuộc dự án"):
                    bridge.media_url(str(external_image))

                job = snapshot["job"]
                job["shots"][0]["start"]["paths"] = [str(external_image)]
                bridge.save_project(job)
                self.assertEqual(
                    bridge.media_url(str(external_image)),
                    external_image.as_uri(),
                )

    def test_media_server_supports_byte_range_requests_for_video(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "clip.mp4"
            video.write_bytes(b"0123456789")
            server = MediaServer()
            try:
                url = server.url_for(video)
                request = Request(url, headers={"Range": "bytes=3-6"})
                with urlopen(request, timeout=5) as response:
                    self.assertEqual(response.status, 206)
                    self.assertEqual(response.headers["Content-Range"], "bytes 3-6/10")
                    self.assertEqual(response.read(), b"3456")
                self.assertNotIn(str(video), url)
            finally:
                server.close()


if __name__ == "__main__":
    unittest.main()
