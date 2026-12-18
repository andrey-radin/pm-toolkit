"""Границы новых операций: конфигурация сервера, редакции и изоляция файлов."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pm_toolkit.app import create_app
from pm_toolkit.store import WorkspaceStore


class CloseoutApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = WorkspaceStore(root / "db.sqlite3", root / "files")
        self.client = AsyncClient(transport=ASGITransport(app=create_app(self.store, serve_ui=False)),
                                  base_url="http://testserver")
        response = await self.client.post("/api/projects", data={"state": json.dumps({"name": "Маяк"})})
        self.project = response.json()

    async def asyncTearDown(self):
        await self.client.aclose()
        self.temp.cleanup()

    async def test_model_disabled_and_untrusted_provider_fields_rejected(self):
        with patch.dict("os.environ", {}, clear=True):
            status = await self.client.get("/api/model-status")
            self.assertFalse(status.json()["configured"])
            self.assertNotIn("api_key", status.json())
            url = f"/api/projects/{self.project['id']}/model-runs"
            failed = await self.client.post(url, json={"text": "Глава"})
            self.assertEqual(failed.status_code, 503)
            injected = await self.client.post(url, json={"text": "Глава", "endpoint": "http://private"})
            self.assertEqual(injected.status_code, 422)

    async def test_guide_requires_filled_saved_chapters_and_existing_project(self):
        url = f"/api/projects/{self.project['id']}/guide-releases"
        self.assertEqual((await self.client.get(url)).json(), [])
        wrong_revision = await self.client.post(url, json={"expected_revision": 999})
        self.assertEqual(wrong_revision.status_code, 409)
        incomplete = await self.client.post(url, json={"expected_revision": self.project["revision"]})
        self.assertEqual(incomplete.status_code, 422)
        missing = await self.client.get("/api/projects/" + "f" * 32 + "/guide-releases")
        self.assertEqual(missing.status_code, 404)
