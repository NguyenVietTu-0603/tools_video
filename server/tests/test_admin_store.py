import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import admin_store


class AdminStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp.name) / "runs"
        self.data_dir.mkdir()
        self.data_patch = patch.object(admin_store.config, "DATA_DIR", self.data_dir)
        self.data_patch.start()
        self.provider_patch = patch.object(admin_store.config, "KLING_API_KEY", "")
        self.provider_patch.start()
        self.client_patch = patch.object(admin_store.config, "STUDIO_TOKEN", "")
        self.client_patch.start()
        admin_store.initialize()

    def tearDown(self):
        self.client_patch.stop()
        self.provider_patch.stop()
        self.data_patch.stop()
        self.temp.cleanup()

    def test_admin_password_and_session_are_stored_as_credentials(self):
        self.assertTrue(admin_store.setup_needed())
        admin_store.create_admin("admin", "long-enough-password")
        self.assertFalse(admin_store.setup_needed())
        self.assertTrue(admin_store.verify_admin("admin", "long-enough-password"))
        self.assertFalse(admin_store.verify_admin("admin", "wrong-password"))

        session = admin_store.create_session()
        self.assertTrue(admin_store.valid_session(session))
        admin_store.delete_session(session)
        self.assertFalse(admin_store.valid_session(session))

    def test_client_key_is_bound_to_provider_and_can_be_revoked(self):
        provider = admin_store.create_provider_key("Kling A", "secret-a")
        client, token = admin_store.create_client_key("Client A", provider["id"])
        self.assertEqual(client["providerKeyId"], provider["id"])
        self.assertEqual(admin_store.get_provider_secret(provider["id"]), "secret-a")
        self.assertEqual(
            admin_store.authenticate_client(token),
            {"id": client["id"], "providerKeyId": provider["id"]},
        )

        admin_store.update_client_key(
            client["id"], name="Client A", provider_key_id=provider["id"], active=False,
        )
        self.assertIsNone(admin_store.authenticate_client(token))

    def test_usage_totals_follow_client_and_provider_assignments(self):
        provider_a = admin_store.create_provider_key("Kling A", "secret-a")
        provider_b = admin_store.create_provider_key("Kling B", "secret-b")
        client, _ = admin_store.create_client_key("Client A", provider_a["id"])
        admin_store.record_usage(
            "run-1", client["id"], provider_a["id"], requests=2, responses=2,
            video_fee_vnd=150,
        )
        admin_store.record_usage(
            "run-1", client["id"], provider_b["id"], requests=1, responses=1,
            video_fee_vnd=50,
        )

        self.assertEqual(
            admin_store.get_usage("run-1"),
            {"requests": 3, "responses": 3, "videoFeeVnd": 200.0},
        )
        self.assertEqual(admin_store.list_runs_usage()["run-1"]["requests"], 3)
        client_stats = next(row for row in admin_store.list_client_keys() if row["id"] == client["id"])
        self.assertEqual(client_stats["videoFeeVnd"], 200)
        provider_stats = {row["id"]: row for row in admin_store.list_provider_keys()}
        self.assertEqual(provider_stats[provider_a["id"]]["videoFeeVnd"], 150)
        self.assertEqual(provider_stats[provider_b["id"]]["videoFeeVnd"], 50)


if __name__ == "__main__":
    unittest.main()
