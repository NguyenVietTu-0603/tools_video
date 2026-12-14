import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import admin_store
import app


class AdminApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(admin_store.config, "DATA_DIR", Path(self.temp.name) / "runs"),
            patch.object(admin_store.config, "KLING_API_KEY", ""),
            patch.object(admin_store.config, "STUDIO_TOKEN", ""),
            patch.object(app.provider, "system_status", return_value={"maintenance": False}),
        ]
        for item in self.patches:
            item.start()
        admin_store.initialize()
        self.client = TestClient(app.app)

    def tearDown(self):
        self.client.close()
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_admin_login_and_client_key_lifecycle(self):
        self.assertEqual(self.client.get("/admin/api/overview").status_code, 401)
        self.assertTrue(self.client.get("/admin/api/setup").json()["setupNeeded"])

        bootstrap = self.client.post(
            "/admin/api/bootstrap",
            json={"username": "admin", "password": "a-very-long-password"},
        )
        self.assertEqual(bootstrap.status_code, 200)
        self.assertEqual(self.client.get("/admin/api/overview").status_code, 200)

        provider = self.client.post(
            "/admin/api/provider-keys",
            json={"name": "Kling", "apiKey": "provider-secret", "active": True},
        )
        self.assertEqual(provider.status_code, 200)
        self.assertNotIn("provider-secret", provider.text)
        provider_id = provider.json()["item"]["id"]
        created = self.client.post(
            "/admin/api/client-keys",
            json={"name": "Client", "providerKeyId": provider_id},
        )
        self.assertEqual(created.status_code, 200)
        token = created.json()["clientKey"]
        self.assertTrue(token.startswith("sk_client_"))

        self.assertEqual(
            self.client.post("/v1/runs", data={"config": "{"}).status_code,
            401,
        )
        accepted = self.client.post(
            "/v1/runs",
            headers={"Authorization": "Bearer " + token},
            data={"config": "{"},
        )
        self.assertEqual(accepted.status_code, 400)

        key_id = created.json()["item"]["id"]
        revoked = self.client.patch(
            "/admin/api/client-keys/" + str(key_id),
            json={
                "name": "Client",
                "providerKeyId": provider_id,
                "active": False,
            },
        )
        self.assertEqual(revoked.status_code, 200)
        denied = self.client.post(
            "/v1/runs",
            headers={"Authorization": "Bearer " + token},
            data={"config": "{}"},
        )
        self.assertEqual(denied.status_code, 401)


if __name__ == "__main__":
    unittest.main()
