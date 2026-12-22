"""Проверка постоянного хранилища проектов и локального API."""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from urllib.parse import quote, unquote
from pathlib import Path

try:
    from anchor7.testing import evidence
except ModuleNotFoundError:  # ANCHOR7 is the owner's development tool, not a project dependency
    from contextlib import nullcontext

    class _LocalEvidence:
        def record(self, *args, **kwargs):
            return None

        def __call__(self, *args, **kwargs):
            return nullcontext()

    evidence = _LocalEvidence()
import pymupdf
from httpx import ASGITransport, AsyncClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pm_toolkit.app import RequestBodyLimitMiddleware, create_app
from pm_toolkit.materials import extract_material
from pm_toolkit.model_ledger import ModelUsage, tracked_model_call
from pm_toolkit.schemas import ProjectState
from pm_toolkit.store import (
    Attachment,
    FileIntegrityError,
    FileNotFound,
    ProjectNotFound,
    RevisionConflict,
    SourceHistoryConflict,
    WorkspaceStore,
)


def record_event(logs, event, expectation, invariant, **details):
    record = next(item for item in logs.records if item.getMessage() == event)
    if os.environ.get("ANCHOR7_RUN_ID"):
        evidence.record(expectation, invariant, anchor=Path(record.pathname).relative_to(
            Path(__file__).resolve().parents[1]).as_posix(), proof={"event": record.getMessage(), **details})


class WorkspaceStoreTests(unittest.TestCase):
    def test_package_load(self):
        with self.assertLogs("pm_toolkit", level="DEBUG") as logs:
            importlib.reload(sys.modules["pm_toolkit"])
        record_event(logs, "workspace.loaded", "EXP-PACKAGE-001", "INV-FOUNDATION-PACKAGE-001")

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.db = root / "db.sqlite3"
        self.files = root / "files"
        self.store = WorkspaceStore(self.db, self.files)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def create_project(self, name: str = "Маяк", site: str = "") -> dict:
        return self.store.create_project(ProjectState(name=name, site=site))

    def test_scope_requires_approved_version_and_included_rows(self) -> None:
        project = self.create_project()
        offer = {"rows": [{"included": True}, {"included": False}]}
        project.update(versions=[offer], scopeVersion=1)
        with self.assertRaises(ValueError):
            ProjectState.model_validate(project)
        offer["approvedAt"] = "2026-12-13T10:00:00Z"
        decision = {"text": "Поиск", "rows": [0], "status": "matched", "reason": "Договор"}
        project["scopeReviews"] = {"1": {"FR-1": decision}}
        self.store.save_project(project["id"], 1, project)
        self.assertEqual(self.store.get_project(project["id"])["scopeReviews"], project["scopeReviews"])
        for rows in ([], [1], [2]):
            decision["rows"] = rows
            with self.assertRaises(ValueError):
                ProjectState.model_validate(project)

    def test_code_evidence_is_versioned_immutable_and_has_verified_excerpt(self) -> None:
        project = self.create_project()
        project.update(repo="Discovery-to-Specification", base="eb80b56", head="d144fcf")
        self.store.save_project(project["id"], 1, project)
        item = {
            "id": "proof-1", "claim": "Меню содержит ссылку на экспертизу", "requirement": "FR-1",
            "wording": "Добавить экспертизу в меню", "stand": "", "build": "", "observation": "",
            "repo": "Discovery-to-Specification", "ref": "d144fcf", "path": "web/components/AppShell.tsx",
            "start": 15, "end": 15, "finding": "supports", "note": "Статический код, не проверяет доступность страницы",
            "excerpt": '  { href: "/review", label: "Экспертиза", icon: "◎" },',
            "digest": hashlib.sha256('  { href: "/review", label: "Экспертиза", icon: "◎" },'.encode()).hexdigest(),
        }
        project["codeEvidence"] = [item]
        self.store.save_project(project["id"], 2, project)
        self.assertEqual(self.store.get_project(project["id"])["codeEvidence"], [item])
        for invalid in ({"excerpt": "подмена"}, {"end": 16}, {"stand": "локально", "build": "eb80b56", "observation": "видно"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ProjectState.model_validate({**project, "codeEvidence": [{**item, **invalid}]})
        item["note"] = "Подмена"
        with self.assertRaises(ValueError):
            self.store.save_project(project["id"], 3, project)
        item["note"] = "Статический код, не проверяет доступность страницы"
        item["ref"] = "main"
        with self.assertRaises(ValueError):
            ProjectState.model_validate(project)

    def test_client_choice_preserves_recommendation_and_answer_history(self) -> None:
        project = self.create_project()
        key = project["id"]
        project["questions"] = [{"text": "Вакансии?", "answer": "Ссылка"}]
        card = {"question": 0, "options": ["Ссылка", "Карточки"], "recommended": 1, "history": []}
        project["decisions"] = [card]
        self.store.save_project(key, 1, project)
        entry = {"selected": 0, "answer": "Ссылка", "basis": " ", "recorded": "2026-12-14T10:00:00Z"}
        card["history"].append(entry)
        with self.assertRaises(ValueError):
            self.store.save_project(key, 2, project)
        entry["basis"] = "Протокол 1"
        self.store.save_project(key, 2, project)
        project["questions"][0]["answer"] = "Карточки"
        card["history"].append({**entry, "selected": 1, "basis": "Протокол 2"})
        with self.assertRaises(ValueError):
            self.store.save_project(key, 3, project)
        card["history"][1]["answer"] = "Карточки"
        self.store.save_project(key, 3, project)
        saved = self.store.get_project(key)["decisions"][0]
        self.assertEqual(saved["recommended"], 1)
        self.assertEqual([h["selected"] for h in saved["history"]], [0, 1])
        entry["basis"] = "Подмена"
        with self.assertRaises(ValueError):
            self.store.save_project(key, 4, project)

    def test_choice_source_must_belong_to_project(self) -> None:
        project = self.create_project()
        project["sources"] = [{"id": "minutes", "kind": "Встреча", "title": "Протокол 1"}]
        project["questions"] = [{"text": "Вакансии?", "answer": "Ссылка"}]
        entry = {"selected": 0, "answer": "Ссылка", "basis": "Пункт 2", "recorded": "2026-12-14", "sourceId": "other"}
        project["decisions"] = [{"question": 0, "options": ["Ссылка", "Карточки"], "history": [entry]}]
        with self.assertRaisesRegex(ValueError, "Материал решения"):
            self.store.save_project(project["id"], 1, project)
        entry["sourceId"] = "minutes"
        self.store.save_project(project["id"], 1, project)
        saved = self.store.get_project(project["id"])
        self.assertEqual(saved["decisions"][0]["history"][0]["sourceId"], "minutes")
        saved["decisions"][0]["history"][0]["sourceId"] = ""
        with self.assertRaisesRegex(ValueError, "новой записью"):
            self.store.save_project(project["id"], 2, saved)

    def test_acceptance_check_requires_observation_and_unique_key(self) -> None:
        project = self.create_project()
        project["appendix"] = "### FR-1 Поиск\n- Видны страницы"
        check = {"key": "FR-1:1", "criterion": "Видны страницы", "wording": "Поиск", "given": "Страница",
                 "action": "Найти", "expected": "Страница в выдаче", "status": "passed", "evidence": "Найдена"}
        for checks in ([check, check], [{**check, "evidence": " "}], [{**check, "action": ""}],
                       [{**check, "status": "blocked", "evidence": ""}]):
            with self.subTest(checks=checks), self.assertRaises(ValueError):
                self.store.save_project(project["id"], 1, {**project, "checks": checks})
        self.store.save_project(project["id"], 1, {**project, "checks": [check]})
        saved = self.store.get_project(project["id"])
        self.assertEqual(saved["checks"], [check])
        self.assertEqual(saved["appendix"], project["appendix"])

    def test_page_snapshot_preserves_versions_and_rejects_invalid_content(self) -> None:
        project = self.create_project()
        key = project["id"]
        text = "Обзор\r\nСтраница\r\n"
        page = {"url": "https://example.org/company/?lang=ru", "start": 2, "end": 2}
        snapshot = {"kind": "Клиент", "path": "pages/company.md", "captured": "2026-12-14T10:00:00Z",
                    "text": text, "digest": hashlib.sha256(text.encode()).hexdigest(), "pages": [page]}
        for invalid in ({"text": "Замена"}, {"pages": [{**page, "end": 4}]},
                        {"pages": [{**page, "start": 3, "end": 3}]}, {"pages": [page, page]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.store.save_project(key, 1, {**project, "snapshots": [{**snapshot, **invalid}]})
        self.store.save_project(key, 1, {**project, "snapshots": [snapshot]})
        with self.assertRaisesRegex(ValueError, "нельзя заменить"):
            self.store.save_project(key, 2, project)
        restored = self.store.restore_revision(key, 1, 2)
        self.assertEqual(restored["snapshots"], [snapshot])

    def test_tracker_tasks_stay_with_approved_offer(self) -> None:
        project = self.create_project()
        key = project["id"]
        task = dict(number="PM-1", version=1, row=0, role="dev", actual=100, remaining=None,
                    scope="Поиск", decision="DEC-1", acceptance="Найти товар")
        offer = {"rows": [{"dev": 80, "design": 0}]}
        project.update(versions=[offer], tasks=[task])
        with self.assertRaises(ValueError):
            self.store.save_project(key, 1, project)
        offer["approvedAt"] = "2026-12-14T12:00:00Z"
        for patch in ({"role": "design"}, {"actual": -1}, {"remaining": 0.001}, {"row": 1}):
            with self.assertRaises(ValueError):
                self.store.save_project(key, 1, {**project, "tasks": [{**task, **patch}]})
        with self.assertRaises(ValueError):
            self.store.save_project(key, 1, {**project, "tasks": [task, {**task, "number": " pm-1 "}]})
        saved = self.store.save_project(key, 1, project)
        self.store.save_project(key, 2, saved)
        self.assertEqual(self.store.get_project(key)["tasks"], [task])
        saved["tasks"][0].update(actual=98, remaining=0)
        self.store.save_project(key, 3, self.store.get_project(key) | {"tasks": saved["tasks"]})
        self.assertEqual(self.store.restore_revision(key, 1, 4)["tasks"], [{**task, "actual": 98, "remaining": 0}])

    def test_offer_history_survives_edits_and_restore(self) -> None:
        project = self.create_project()
        key = project["id"]
        project["versions"] = [{"hours": 12, "amount": 18000, "rows": [], "rate": 1500}]
        project = self.store.save_project(key, 1, project)
        project["versions"][0]["approvedAt"] = "2026-12-13T10:00:00Z"
        project = self.store.save_project(key, 2, project)
        project["versions"].append({"hours": 16, "amount": 24000, "rows": [], "rate": 1500})
        with self.assertLogs("pm_toolkit.store") as logs:
            self.store.save_project(key, 3, project)
        saved = self.store.get_project(key)
        self.assertEqual(saved["versions"][0]["amount"], 18000)
        for replacement in ([], [{**saved["versions"][0], "amount": 0}, saved["versions"][1]]):
            with self.assertRaises(ValueError):
                self.store.save_project(key, 4, {**saved, "versions": replacement})
        restored = self.store.restore_revision(key, 1, 4)
        self.assertEqual(restored["versions"], saved["versions"])
        record_event(logs, "offer.history_preserved", "EXP-OFFER-001", "INV-OFFER-STORE-001",
                     amounts=[v["amount"] for v in restored["versions"]])

    def test_offer_settings_keep_vat_rate(self) -> None:
        project = self.create_project()
        key = project["id"]
        project["offerSettings"] = {"vatRate": 20, "management": 5}
        project = self.store.save_project(key, 1, project)
        self.assertEqual(project["offerSettings"]["vatRate"], 20)
        reopened = self.store.get_project(key)
        self.assertEqual(reopened["offerSettings"], {"vatRate": 20, "management": 5})
        reopened["offerSettings"]["vatRate"] = 0
        self.store.save_project(key, 2, reopened)
        self.assertEqual(self.store.get_project(key)["offerSettings"]["vatRate"], 0)

    def test_projects_without_site_or_with_same_site_are_isolated(self) -> None:
        with self.assertLogs("pm_toolkit.store") as logs:
            first = self.create_project("Без сайта")
        self.assertEqual(self.store.get_project(logs.records[0].project_id)["id"], first["id"])
        record_event(logs, "workspace.created", "EXP-CREATE-001", "INV-FOUNDATION-STORE-001", project_id=first["id"])
        second = self.create_project("Маяк", "https://example.test")
        third = self.create_project("Клиника", "https://example.test")

        self.assertNotEqual(first["id"], second["id"])
        self.assertNotEqual(second["id"], third["id"])
        self.assertEqual({item["id"] for item in self.store.list_projects()}, {first["id"], second["id"], third["id"]})
        if os.environ.get("ANCHOR7_RUN_ID"):
            with evidence(
                "EXP-FOUNDATION-001",
                anchor="src/pm_toolkit/store.py",
                proof={"project_ids": [first["id"], second["id"], third["id"]], "same_domain_isolated": True},
            ):
                self.assertEqual(len({first["id"], second["id"], third["id"]}), 3)

        self.store.add_source(first["id"], 1, {"kind": "Встреча", "title": "Планёрка", "text": "Первая"})
        second_after = self.store.add_source(
            second["id"], 1, {"kind": "Встреча", "title": "Планёрка", "text": "Вторая"}
        )
        self.assertEqual(second_after["sources"][0]["text"], "Вторая")
        self.assertEqual(self.store.get_project(first["id"])["sources"][0]["text"], "Первая")
        self.assertEqual(self.store.get_project(third["id"])["sources"], [])

    def test_meetings_on_same_day_keep_distinct_times_and_text(self) -> None:
        project = self.create_project()
        first = self.store.add_source(
            project["id"],
            1,
            {
                "kind": "Встреча",
                "title": "Планирование",
                "text": "Первая запись",
                "occurredAt": "2026-12-13T10:00:00+03:00",
            },
        )
        second = self.store.add_source(
            project["id"],
            first["revision"],
            {
                "kind": "Встреча",
                "title": "Приёмка",
                "text": "Вторая запись",
                "occurredAt": "2026-12-13T16:00:00+03:00",
            },
        )

        self.assertEqual([item["title"] for item in second["sources"]], ["Планирование", "Приёмка"])
        self.assertEqual([item["text"] for item in second["sources"]], ["Первая запись", "Вторая запись"])
        self.assertNotEqual(second["sources"][0]["occurredAt"], second["sources"][1]["occurredAt"])
        if os.environ.get("ANCHOR7_RUN_ID"):
            with evidence(
                "EXP-FOUNDATION-001",
                anchor="tests/test_workspace.py",
                proof={"same_day_meetings": [item["occurredAt"] for item in second["sources"]]},
            ):
                self.assertEqual(len({item["occurredAt"][:10] for item in second["sources"]}), 1)

    def test_source_history_is_append_only_and_revision_conflicts_are_rejected(self) -> None:
        project = self.store.create_project(
            ProjectState(
                name="Маяк",
                sources=[{"kind": "Встреча", "title": "Старт", "text": "Исходная запись"}],
            )
        )
        changed = dict(project, name="Обновлённое название")
        saved = self.store.save_project(project["id"], 1, changed)
        self.assertEqual(saved["revision"], 2)
        with self.assertRaises(RevisionConflict):
            self.store.save_project(project["id"], 1, changed)

        with self.assertRaises(SourceHistoryConflict):
            self.store.save_project(project["id"], 2, dict(saved, sources=[]))

    def test_restore_old_revision_creates_a_new_revision_and_survives_restart(self) -> None:
        first = self.create_project("Первая редакция")
        second = self.store.save_project(first["id"], 1, dict(first, name="Вторая редакция"))
        restored = self.store.restore_revision(first["id"], 1, second["revision"])

        self.assertEqual(restored["name"], "Первая редакция")
        self.assertEqual(restored["revision"], 3)
        restarted = WorkspaceStore(self.db, self.files)
        self.assertEqual(restarted.get_project(first["id"])["name"], "Первая редакция")
        self.assertEqual([row["revision"] for row in restarted.list_revisions(first["id"])], [3, 2, 1])
        if os.environ.get("ANCHOR7_RUN_ID"):
            with evidence(
                "EXP-FOUNDATION-001",
                anchor="tests/test_workspace.py",
                proof={"restart_revision": restarted.get_project(first["id"])["revision"], "history": [3, 2, 1]},
            ):
                self.assertEqual(restarted.get_project(first["id"])["name"], "Первая редакция")

    def test_restore_keeps_append_only_records_added_later(self) -> None:
        project = self.store.create_project(
            ProjectState(
                name="Старая редакция",
                sources=[{"kind": "Встреча", "title": "Старый источник", "text": "Раньше"}],
            )
        )
        key = project["id"]
        question = {"text": "Вакансии?", "answer": "Ссылка"}
        card = {"question": 0, "options": ["Ссылка", "Карточки"], "recommended": 1, "history": []}
        check = {
            "key": "FR-1:1", "criterion": "Видны страницы", "wording": "Поиск", "given": "Страница",
            "action": "Найти", "expected": "Страница в выдаче", "status": "passed", "evidence": "Найдена",
        }
        offer = {"rows": [{"included": True}], "approvedAt": "2026-12-13T10:00:00Z"}
        scope = {"text": "Поиск", "rows": [0], "status": "matched", "reason": "Договор"}
        project.update(
            name="Текущая редакция",
            questions=[question],
            decisions=[card],
            checks=[check],
            versions=[offer],
            scopeVersion=1,
            scopeReviews={"1": {"FR-1": scope}},
        )
        self.store.save_project(key, 1, project)
        self.store.add_source(key, 2, {"kind": "Встреча", "title": "Новый источник", "text": "Позже"})

        line = (Path(__file__).resolve().parents[1] / "src" / "pm_toolkit" / "store.py").read_text(
            encoding="utf-8"
        ).splitlines()[0]
        proof = {
            "id": "proof-restore", "claim": "Восстановление сохраняет свидетельства", "requirement": "FR-1",
            "wording": "Не терять записи", "repo": "pm-toolkit", "ref": "v2", "path": "src/pm_toolkit/store.py",
            "start": 1, "end": 1, "finding": "supports", "note": "Проверено тестом", "excerpt": line,
            "digest": hashlib.sha256(line.encode()).hexdigest(),
        }
        current = self.store.get_project(key)
        current["repo"] = "pm-toolkit"
        current["base"] = "v1"
        current["head"] = "v2"
        current["codeEvidence"] = [proof]
        current["decisions"][0]["history"].append(
            {"selected": 0, "answer": "Ссылка", "basis": "Протокол", "recorded": "2026-12-14T10:00:00Z"}
        )
        self.store.save_project(key, 3, current)

        restored = self.store.restore_revision(key, 1, 4)

        self.assertEqual(restored["name"], "Старая редакция")
        self.assertEqual([source["title"] for source in restored["sources"]], ["Старый источник", "Новый источник"])
        self.assertEqual(restored["questions"], [question])
        self.assertEqual(len(restored["decisions"][0]["history"]), 1)
        self.assertEqual(restored["checks"], [check])
        self.assertEqual(restored["codeEvidence"][0]["id"], proof["id"])
        self.assertEqual(restored["codeEvidence"][0]["excerpt"], proof["excerpt"])
        self.assertEqual(restored["scopeReviews"], {"1": {"FR-1": scope}})
        self.assertEqual(restored["scopeVersion"], 1)
        self.assertEqual(restored["versions"], [offer])

    def test_attachment_rejects_unsafe_project_id_before_filesystem(self) -> None:
        root = Path(self.temp.name).resolve()
        outside = root.parent / f"escape-{root.name}"
        for project_id in (f"..\\..\\{outside.name}", str(outside), f"C:\\Temp\\{outside.name}"):
            with self.subTest(project_id=project_id), self.assertRaises(ProjectNotFound):
                self.store.add_source(
                    project_id,
                    1,
                    {"kind": "Встреча", "title": "Обход", "text": ""},
                    Attachment("проба.txt", "text/plain", b"x"),
                )
        self.assertFalse(outside.exists())
        self.assertFalse(Path(f"C:\\Temp\\{outside.name}").exists())
        with self.assertRaises(ProjectNotFound):
            self.store.add_source(
                "a" * 32,
                1,
                {"kind": "Встреча", "title": "Нет проекта", "text": ""},
                Attachment("проба.txt", "text/plain", b"x"),
            )
        self.assertEqual(list(self.files.iterdir()), [])

    def test_attachments_have_digest_and_are_project_scoped(self) -> None:
        payload = b"original client brief\n"
        project = self.store.create_project(
            ProjectState(name="Маяк"), [Attachment("..\\folder/бриф.txt", "text/plain", payload)]
        )
        source = project["sources"][0]
        stored = self.store.get_file(project["id"], source["fileId"])
        self.assertEqual(stored.path.read_bytes(), payload)
        self.assertEqual(source["sha256"], hashlib.sha256(payload).hexdigest())
        with self.assertRaises(FileNotFound):
            self.store.get_file("another-project", source["fileId"])
        if os.environ.get("ANCHOR7_RUN_ID"):
            with evidence(
                "EXP-FOUNDATION-001",
                anchor="src/pm_toolkit/store.py",
                proof={"sha256": source["sha256"], "size": source["size"]},
            ):
                self.assertEqual(source["sha256"], hashlib.sha256(stored.path.read_bytes()).hexdigest())

    def test_tampered_attachment_fails_digest_verification(self) -> None:
        project = self.store.create_project(
            ProjectState(name="Маяк"), [Attachment("brief.txt", "text/plain", b"original")]
        )
        source = project["sources"][0]
        stored = self.store.get_file(project["id"], source["fileId"])
        stored.path.write_bytes(b"changed")
        with self.assertRaises(FileIntegrityError):
            self.store.get_file(project["id"], source["fileId"])

    def test_model_attempt_exists_before_call_and_records_unknown_cost_as_incomplete(self) -> None:
        project = self.create_project()

        async def invoke() -> str:
            rows = self.store.get_project(project["id"])
            self.assertEqual(rows["revision"], 1)
            with self.store._connection() as connection:
                attempt = connection.execute("SELECT * FROM model_attempts").fetchone()
            self.assertIsNotNone(attempt)
            self.assertEqual(attempt["status"], "started")
            return "ответ"

        with self.assertLogs("pm_toolkit") as logs:
            response = asyncio.run(tracked_model_call(
                self.store,
                project_id=project["id"],
                provider="test-provider",
                model="test-model",
                prompt_version="v1",
                call=invoke,
                usage_of=lambda _: ModelUsage(input_tokens=12, output_tokens=7),
            ))
        self.assertEqual(response, "ответ")
        with self.store._connection() as connection:
            row = connection.execute("SELECT * FROM model_attempts").fetchone()
        self.assertEqual(row["status"], "success")
        self.assertEqual(row["duration_ms"] >= 0, True)
        self.assertEqual(row["input_tokens"], 12)
        self.assertEqual([r.getMessage() for r in logs.records], ["model.attempt_started", "model.call"])
        self.assertEqual([r.attempt_id for r in logs.records], [row["id"], row["id"]])
        record_event(logs, "model.attempt_started", "EXP-ATTEMPT-001", "INV-MODEL-ATTEMPT-001", attempt_id=row["id"])
        record_event(logs, "model.call", "EXP-CALL-001", "INV-MODEL-LEDGER-001", attempt_id=row["id"])
        self.assertEqual(row["cost_complete"], 0)
        self.assertIsNone(row["cost_micros"])
        if os.environ.get("ANCHOR7_RUN_ID"):
            with evidence(
                "EXP-MODEL-LOG-001",
                anchor="src/pm_toolkit/model_ledger.py",
                proof={"status": row["status"], "duration_ms": row["duration_ms"], "cost_complete": False},
            ):
                self.assertEqual(row["status"], "success")

    def test_model_failure_is_recorded_and_original_error_is_reraised(self) -> None:
        project = self.create_project()

        async def fail() -> str:
            raise TimeoutError("synthetic timeout")

        with self.assertRaises(TimeoutError):
            asyncio.run(
                tracked_model_call(
                    self.store,
                    project_id=project["id"],
                    provider="test-provider",
                    model="test-model",
                    prompt_version="v1",
                    call=fail,
                )
            )
        with self.store._connection() as connection:
            row = connection.execute("SELECT * FROM model_attempts").fetchone()
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["error_code"], "TimeoutError")
        if os.environ.get("ANCHOR7_RUN_ID"):
            with evidence(
                "EXP-MODEL-LOG-001",
                anchor="src/pm_toolkit/model_ledger.py",
                proof={"status": row["status"], "duration_ms": row["duration_ms"], "error_code": row["error_code"]},
            ):
                self.assertEqual(row["status"], "failed")


class MaterialTests(unittest.TestCase):
    def test_pdf_table_and_unreadable_page(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            for x in (30, 170, 310):
                page.draw_line((x, 30), (x, 130))
            for y in (30, 80, 130):
                page.draw_line((30, y), (310, y))
            for x, y, value in [(40, 60, 'Work'), (180, 60, 'Cost'), (40, 110, 'Catalog'), (180, 110, '12500')]:
                page.insert_text((x, y), value)
            doc.new_page()
            pdf = doc.tobytes()
        with patch.dict(os.environ, TESSDATA_PREFIX='missing-tessdata'):
            text, report = extract_material('mixed.pdf', pdf)
        self.assertIn('[Страница 1]', text)
        self.assertIn('Work | Cost\nCatalog | 12500', text)
        self.assertEqual(text.count('12500'), 1)
        self.assertEqual((report.extracted, report.pages), (1, 2))
        self.assertTrue(any('Стр. 2' in warning for warning in report.warnings))
        self.assertTrue(extract_material('broken.pdf', b'broken')[1].warnings)

    def test_docx_text_and_table(self):
        document = (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            '<w:p><w:r><w:t>Цель проекта</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>Срок</w:t><w:tab/><w:t>15.12.2026</w:t></w:r></w:p>'
            '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Работа</w:t></w:r></w:p></w:tc>'
            '<w:tc><w:p><w:r><w:t>12500</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
            '<w:p><w:del><w:r><w:delText>Удалено</w:delText></w:r></w:del>'
            '<w:ins><w:r><w:t>Добавлено</w:t></w:r></w:ins></w:p>'
            '</w:body></w:document>'
        )
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('word/document.xml', document)
        text, report = extract_material('brief.docx', buffer.getvalue())
        self.assertIn('Цель проекта', text)
        self.assertIn('Срок\t15.12.2026', text)
        self.assertIn('Работа | 12500', text)
        self.assertIn('Добавлено', text)
        self.assertNotIn('Удалено', text)
        self.assertEqual(report.method, 'DOCX')
        self.assertTrue(any('Таблица 1' in warning for warning in report.warnings))
        self.assertTrue(extract_material('broken.docx', b'broken')[1].warnings)

    def test_docx_rejects_entities_and_oversized_xml(self):
        entity = (
            '<!DOCTYPE w:document [<!ENTITY x "раздувается">]>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:body></w:document>'
        )
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('word/document.xml', entity)
        self.assertTrue(extract_material('entity.docx', buffer.getvalue())[1].warnings)

        document = (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p><w:r><w:t>Текст</w:t></w:r></w:p></w:body></w:document>'
        )
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('word/document.xml', document)
        with patch('pm_toolkit.materials._DOCX_XML_LIMIT', 10):
            self.assertTrue(extract_material('big.docx', buffer.getvalue())[1].warnings)

    def test_embedded_html_data_without_scripts(self):
        html = ('<p>Атлас</p><script>window.__CATALOG__={"units":[{"name":"Гора",'
                '"image":"data:image/png;base64,AAAA","services":["Добыча"]}]}</script>'
                '<script>function ignored() {}</script>').encode()
        text, report = extract_material('atlas.html', html)
        self.assertIn('[Встроенные данные __CATALOG__]', text)
        self.assertIn('Гора', text)
        self.assertIn('Добыча', text)
        self.assertNotIn('data:image', text)
        self.assertNotIn('ignored', text)
        self.assertTrue(any('__CATALOG__' in warning for warning in report.warnings))

    def test_russian_scan_when_language_data_available(self):
        folder = Path(os.environ.get('TESSDATA_PREFIX') or Path(sys.prefix) / 'tessdata')
        if not all((folder / f'{lang}.traineddata').is_file() for lang in ('rus', 'eng')):
            self.skipTest('Нет локальных языковых данных OCR')
        sample = Path(__file__).resolve().parents[1] / 'docs/examples/materials/mixed.pdf'
        text, report = extract_material(sample.name, sample.read_bytes())
        self.assertEqual((report.extracted, report.pages), (2, 3))
        self.assertIn('[Страница 2]\nСрок 15.12.2026 Сумма 12500 руб.', text)
        self.assertTrue(any('Стр. 3' in warning for warning in report.warnings))


class WorkspaceApiTests(unittest.IsolatedAsyncioTestCase):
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

    async def test_materials_roundtrip(self):
        html = '<script>ignored()</script><table><tr><td>Каталог</td><td>12500</td></tr></table>'.encode()
        response = await self.client.post('/api/projects', data={'state': '{"name":"Импорт"}'},
                                          files={'files': ('Смета.html', html, 'text/html')})
        self.assertEqual(response.status_code, 201, response.text)
        url = '/api/projects/' + response.json()['id']
        added = await self.client.post(url + '/sources', data={'kind': 'Письмо', 'title': 'Срок',
            'expected_revision': 1, 'occurredAt': '2026-12-14T12:00:00Z'},
            files={'file': ('Срок.txt', 'До 15.12.2026'.encode('cp1251'), 'text/plain')})
        self.assertEqual(added.status_code, 200, added.text)
        state = (await self.client.get(url)).json()
        table, letter = state['sources']
        self.assertIn('Каталог | 12500', table['text'])
        self.assertNotIn('ignored', table['text'])
        self.assertEqual((await self.client.get(url + '/files/' + table['fileId'])).content, html)
        self.assertEqual(table['sha256'], hashlib.sha256(html).hexdigest())
        self.assertEqual(letter['text'], 'До 15.12.2026')
        self.assertEqual(letter['occurredAt'], '2026-12-14T12:00:00Z')
        self.assertTrue(letter['extraction']['warnings'])
        table['extraction']['method'] = 'Другой способ'
        changed = await self.client.put(url, json={'expected_revision': 2, 'state': state})
        self.assertEqual(changed.status_code, 409)

    async def test_create_upload_reopen_add_meeting_and_restore(self) -> None:
        state = ProjectState(name="Маяк", site="https://same.example").model_dump(by_alias=True)
        created_response = await self.client.post(
            "/api/projects",
            data={"state": json.dumps(state, ensure_ascii=False)},
            files=[("files", ("бриф.txt", b"Brief", "text/plain"))],
        )
        self.assertEqual(created_response.status_code, 201, created_response.text)
        created = created_response.json()
        self.assertEqual(len(created["sources"]), 1)
        source = created["sources"][0]
        file_response = await self.client.get(f"/api/projects/{created['id']}/files/{source['fileId']}")
        self.assertEqual(file_response.content, b"Brief")
        disposition = file_response.headers["content-disposition"]
        encoded_name = disposition.split("filename*=utf-8''")[-1]
        self.assertEqual(unquote(encoded_name), "бриф.txt")

        saved_response = await self.client.put(
            f"/api/projects/{created['id']}",
            json={"expected_revision": 1, "state": dict(created, name="Маяк · новая редакция")},
        )
        self.assertEqual(saved_response.status_code, 200, saved_response.text)
        saved = saved_response.json()
        self.assertEqual(saved["revision"], 2)

        meeting_response = await self.client.post(
            f"/api/projects/{created['id']}/sources",
            data={
                "expected_revision": "2",
                "kind": "Встреча",
                "title": "Итоги встречи",
                "text": "Решение принято",
                "occurredAt": "2026-12-13T16:00:00+03:00",
            },
        )
        self.assertEqual(meeting_response.status_code, 200, meeting_response.text)
        current = (await self.client.get(f"/api/projects/{created['id']}")).json()
        self.assertEqual(current["sources"][0]["sha256"], hashlib.sha256(b"Brief").hexdigest())
        self.assertEqual(current["sources"][1]["text"], "Решение принято")

        with self.assertLogs("pm_toolkit.app") as logs:
            restore = await self.client.post(
                f"/api/projects/{created['id']}/history/1/restore", json={"expected_revision": 3}
            )
        self.assertEqual(restore.status_code, 200, restore.text)
        self.assertEqual(restore.json()["revision"], 4)
        self.assertEqual(restore.json()["name"], "Маяк")
        self.assertEqual(logs.records[0].revision, 1)
        record_event(logs, "workspace.restored", "EXP-RESTORE-001", "INV-FOUNDATION-API-001",
                     original=logs.records[0].revision, revision=restore.json()["revision"])

    async def test_conflicting_update_and_bad_timestamp_do_not_mutate_project(self) -> None:
        created = (await self.client.post(
            "/api/projects", data={"state": json.dumps({"name": "Клиника"})}
        )).json()
        conflict = await self.client.put(
            f"/api/projects/{created['id']}",
            json={"expected_revision": 0, "state": created},
        )
        self.assertEqual(conflict.status_code, 422)
        with self.assertLogs("pm_toolkit.schemas", level="DEBUG") as logs:
            bad_source = await self.client.post(
                f"/api/projects/{created['id']}/sources",
                data={
                    "expected_revision": "1",
                    "kind": "Встреча",
                    "title": "Повреждённая дата",
                    "occurredAt": "вчера",
                },
            )
        self.assertEqual(bad_source.status_code, 422)
        unchanged = (await self.client.get(f"/api/projects/{created['id']}")).json()
        self.assertEqual(unchanged["revision"], 1)
        self.assertEqual(unchanged["sources"], [])
        record_event(logs, "workspace.invalid_timestamp", "EXP-TIMESTAMP-001", "INV-FOUNDATION-SCHEMA-001",
                     status=bad_source.status_code, revision=unchanged["revision"])

    async def test_model_attempt_api_records_before_completion_and_rejects_other_project(self) -> None:
        first = (await self.client.post("/api/projects", data={"state": '{"name":"Первый"}'})).json()
        second = (await self.client.post("/api/projects", data={"state": '{"name":"Второй"}'})).json()
        with self.assertLogs("pm_toolkit.schemas", level="DEBUG") as logs:
            started = await self.client.post(
                f"/api/projects/{first['id']}/model-attempts",
                json={"provider": "test", "model": "fixture", "prompt_version": "v1"},
            )
        self.assertEqual(started.status_code, 201, started.text)
        attempt_id = started.json()["attempt_id"]
        version = self.store.get_model_attempt(attempt_id)["prompt_version"]
        self.assertEqual(version, "v1")
        record_event(logs, "model.attempt_validated", "EXP-PROMPT-001", "INV-MODEL-SCHEMA-001", version=version)
        self.assertEqual(self.store.get_model_attempt(attempt_id)["status"], "started")

        wrong_project = await self.client.post(
            f"/api/projects/{second['id']}/model-attempts/{attempt_id}/finish",
            json={"status": "success"},
        )
        self.assertEqual(wrong_project.status_code, 404)
        self.assertEqual(self.store.get_model_attempt(attempt_id)["status"], "started")

        finished = await self.client.post(
            f"/api/projects/{first['id']}/model-attempts/{attempt_id}/finish",
            json={
                "status": "success",
                "input_tokens": 20,
                "output_tokens": 8,
                "cost_complete": False,
            },
        )
        self.assertEqual(finished.status_code, 200, finished.text)
        self.assertEqual(finished.json()["status"], "success")
        self.assertIsNone(finished.json()["cost_amount"])

    async def test_source_upload_with_path_project_id_is_not_found(self) -> None:
        root = Path(self.temp.name).resolve()
        outside = root.parent / f"api-escape-{root.name}"
        project_id = quote(f"..\\..\\{outside.name}", safe="")
        response = await self.client.post(
            f"/api/projects/{project_id}/sources",
            data={"expected_revision": "1", "kind": "Встреча", "title": "Обход"},
            files={"file": ("проба.txt", b"x", "text/plain")},
        )
        self.assertEqual(response.status_code, 404, response.text)
        self.assertFalse(outside.exists())

    async def test_serves_built_frontend_from_local_app(self) -> None:
        client = AsyncClient(
            transport=ASGITransport(app=create_app(self.store, serve_ui=True)),
            base_url="http://testserver",
        )
        try:
            page = await client.get("/")
            bundle = await client.get("/bundle.js")
        finally:
            await client.aclose()
        self.assertEqual(page.status_code, 200)
        self.assertIn("PM Toolkit", page.text)
        self.assertEqual(bundle.status_code, 200)
        self.assertIn("api/projects", bundle.text)


class RequestBodyLimitTests(unittest.IsolatedAsyncioTestCase):
    async def test_content_length_over_limit_is_rejected(self) -> None:
        reached: list[bool] = []

        async def app(scope, receive, send):
            reached.append(True)

        middleware = RequestBodyLimitMiddleware(app, max_bytes=10)
        messages: list[dict] = []

        async def receive():
            return {"type": "http.request", "body": b""}

        async def send(message):
            messages.append(message)

        await middleware({"type": "http", "headers": [(b"content-length", b"11")]}, receive, send)

        self.assertEqual(reached, [])
        self.assertEqual(messages[0]["status"], 413)
        self.assertIn(b'"detail"', messages[1]["body"])

    async def test_streamed_body_over_limit_is_rejected(self) -> None:
        async def app(scope, receive, send):
            while True:
                message = await receive()
                if not message.get("more_body"):
                    break

        middleware = RequestBodyLimitMiddleware(app, max_bytes=10)
        chunks = [b"123456", b"78901"]
        messages: list[dict] = []

        async def receive():
            body = chunks.pop(0)
            return {"type": "http.request", "body": body, "more_body": bool(chunks)}

        async def send(message):
            messages.append(message)

        await middleware({"type": "http", "headers": []}, receive, send)

        self.assertEqual(messages[0]["status"], 413)


if __name__ == "__main__":
    unittest.main()
