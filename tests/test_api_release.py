"""Проверка исправлений API перед выпуском: коды ответов, поля форм, заголовки и краткий список."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from httpx import ASGITransport, AsyncClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pm_toolkit.app import create_app
from pm_toolkit.store import WorkspaceStore


class ReleaseApiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = WorkspaceStore(root / "db.sqlite3", root / "files")
        self.client = AsyncClient(
            transport=ASGITransport(app=create_app(self.store, serve_ui=False)),
            base_url="http://testserver",
        )

    async def asyncTearDown(self) -> None:
        await self.client.aclose()
        self.temp.cleanup()

    async def create_project(self, name: str = "Маяк") -> dict:
        response = await self.client.post(
            "/api/projects",
            data={"state": json.dumps({"name": name}, ensure_ascii=False)},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    async def test_incomplete_cost_is_unprocessable_but_attempt_conflict_stays_409(self) -> None:
        project = await self.create_project()
        started = await self.client.post(
            f"/api/projects/{project['id']}/model-attempts",
            json={"provider": "test", "model": "fixture", "prompt_version": "v1"},
        )
        self.assertEqual(started.status_code, 201, started.text)
        attempt = started.json()["attempt_id"]
        finish = f"/api/projects/{project['id']}/model-attempts/{attempt}/finish"

        incomplete = await self.client.post(
            finish,
            json={"status": "success", "cost_complete": True},
        )
        self.assertEqual(incomplete.status_code, 422, incomplete.text)

        finished = await self.client.post(
            finish,
            json={"status": "success", "cost_complete": True, "cost_amount": 12.5, "currency": "RUB"},
        )
        self.assertEqual(finished.status_code, 200, finished.text)
        self.assertEqual(finished.json()["cost_amount"], 12.5)
        self.assertIs(finished.json()["cost_complete"], True)

        repeated = await self.client.post(finish, json={"status": "success"})
        self.assertEqual(repeated.status_code, 409, repeated.text)

    async def test_unknown_form_fields_are_rejected_and_known_fields_kept(self) -> None:
        state = json.dumps({"name": "Поля"}, ensure_ascii=False)
        rejected = await self.client.post(
            "/api/projects",
            data={"state": state, "unexpected": "лишнее"},
        )
        self.assertEqual(rejected.status_code, 422, rejected.text)
        self.assertIn("unexpected", rejected.json()["detail"])

        created = await self.client.post("/api/projects", data={"state": state})
        self.assertEqual(created.status_code, 201, created.text)
        project = created.json()

        rejected_source = await self.client.post(
            f"/api/projects/{project['id']}/sources",
            data={"expected_revision": "1", "kind": "Встреча", "title": "Планёрка", "extra": "x"},
        )
        self.assertEqual(rejected_source.status_code, 422, rejected_source.text)
        self.assertIn("extra", rejected_source.json()["detail"])

        accepted = await self.client.post(
            f"/api/projects/{project['id']}/sources",
            data={
                "expected_revision": "1",
                "kind": "Встреча",
                "title": "Планёрка",
                "text": "Решение принято",
                "occurredAt": "2026-12-14T12:00:00Z",
            },
            files={"file": ("заметка.txt", "Текст".encode(), "text/plain")},
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)
        source = accepted.json()["sources"][0]
        self.assertEqual(source["occurredAt"], "2026-12-14T12:00:00Z")
        self.assertEqual(source["fileName"], "заметка.txt")

    async def test_security_headers_include_csp_without_blocking_inline_styles(self) -> None:
        response = await self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        policy = response.headers["content-security-policy"]
        self.assertIn("default-src 'self'", policy)
        self.assertIn("script-src 'self'", policy)
        self.assertIn("style-src 'self' 'unsafe-inline'", policy)
        self.assertIn("img-src 'self' data: blob:", policy)
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.headers["x-frame-options"], "DENY")
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")

    async def test_source_recorded_at_must_be_iso8601(self) -> None:
        state = {
            "name": "Даты",
            "sources": [
                {
                    "kind": "Встреча",
                    "title": "Запись",
                    "text": "Текст",
                    "recordedAt": "вчера",
                }
            ],
        }
        rejected = await self.client.post(
            "/api/projects",
            data={"state": json.dumps(state, ensure_ascii=False)},
        )
        self.assertEqual(rejected.status_code, 422, rejected.text)

        state["sources"][0]["recordedAt"] = "2026-12-14T12:00:00Z"
        accepted = await self.client.post(
            "/api/projects",
            data={"state": json.dumps(state, ensure_ascii=False)},
        )
        self.assertEqual(accepted.status_code, 201, accepted.text)
        self.assertEqual(accepted.json()["sources"][0]["recordedAt"], "2026-12-14T12:00:00Z")

    async def test_project_list_keeps_full_mode_and_adds_summary(self) -> None:
        project = await self.create_project()
        added = await self.client.post(
            f"/api/projects/{project['id']}/sources",
            data={"expected_revision": "1", "kind": "Встреча", "title": "Планёрка", "text": "Текст"},
        )
        self.assertEqual(added.status_code, 200, added.text)
        current = (await self.client.get(f"/api/projects/{project['id']}")).json()
        current["questions"] = [{"text": "Срок?", "answer": "", "origin": "Клиент", "closed": False}]
        saved = await self.client.put(
            f"/api/projects/{project['id']}",
            json={"expected_revision": current["revision"], "state": current},
        )
        self.assertEqual(saved.status_code, 200, saved.text)

        full = (await self.client.get("/api/projects")).json()
        self.assertEqual(len(full), 1)
        self.assertEqual(full[0]["id"], project["id"])
        self.assertIn("visual", full[0])
        self.assertIsInstance(full[0]["sources"], list)
        self.assertEqual(full[0]["revision"], 3)

        summary = (await self.client.get("/api/projects", params={"summary": 1})).json()
        self.assertEqual(
            summary,
            [
                {
                    "id": project["id"],
                    "name": "Маяк",
                    "revision": 3,
                    "questions": 1,
                    "sources": 1,
                    "updatedAt": saved.json()["updatedAt"],
                }
            ],
        )

    async def test_unknown_model_attempt_is_not_found(self) -> None:
        project = await self.create_project()
        response = await self.client.post(
            f"/api/projects/{project['id']}/model-attempts/{'0' * 32}/finish",
            json={"status": "success"},
        )
        self.assertEqual(response.status_code, 404, response.text)
        self.assertIn("Попытка", response.json()["detail"])

    async def test_chapter_fields_are_validated(self) -> None:
        state = {"name": "Главы", "chapters": [{"name": "Вход", "role": "Редактор", "text": 5}]}
        response = await self.client.post(
            "/api/projects",
            data={"state": json.dumps(state, ensure_ascii=False)},
        )
        self.assertEqual(response.status_code, 422, response.text)

    async def test_project_list_supports_limits(self) -> None:
        for name in ("Один", "Два", "Три"):
            await self.create_project(name)
        full = (await self.client.get("/api/projects", params={"summary": 1})).json()
        page = (
            await self.client.get("/api/projects", params={"summary": 1, "limit": 2, "offset": 1})
        ).json()
        self.assertEqual(page, full[1:3])
        self.assertEqual(len((await self.client.get("/api/projects", params={"limit": 1})).json()), 1)
        invalid = await self.client.get("/api/projects", params={"limit": 0})
        self.assertEqual(invalid.status_code, 422)


if __name__ == "__main__":
    unittest.main()
