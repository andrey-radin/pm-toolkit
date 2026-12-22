"""Проверка версий схемы, приватных прав и очистки каталогов после сбоя."""

from __future__ import annotations

import os
import sqlite3
import stat
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pm_toolkit.file_storage as file_storage_module
import pm_toolkit.store as store_module
from pm_toolkit.schemas import ProjectState
from pm_toolkit.store import (
    Attachment,
    RevisionConflict,
    SchemaVersionError,
    WorkspaceStore,
)


class StoreReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.db = root / "db.sqlite3"
        self.files = root / "files"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def user_version(self) -> int:
        with closing(sqlite3.connect(self.db)) as connection:
            return connection.execute("PRAGMA user_version").fetchone()[0]

    def table_names(self) -> set[str]:
        with closing(sqlite3.connect(self.db)) as connection:
            rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            return {row[0] for row in rows}

    def test_migrate_from_zero_creates_current_schema(self) -> None:
        with closing(sqlite3.connect(self.db)):
            pass
        self.assertEqual(self.user_version(), 0)

        WorkspaceStore(self.db, self.files)

        self.assertEqual(self.user_version(), store_module.SCHEMA_VERSION)
        self.assertTrue(
            {"projects", "project_revisions", "project_files", "model_attempts"}
            <= self.table_names()
        )

    def test_existing_version_does_not_reapply_initial_migration(self) -> None:
        WorkspaceStore(self.db, self.files)
        with patch.dict(
            store_module._MIGRATIONS,
            {1: Mock(side_effect=AssertionError("шаг 1 не должен повторяться"))},
        ):
            WorkspaceStore(self.db, self.files)
        self.assertEqual(self.user_version(), store_module.SCHEMA_VERSION)

    def test_reinitialization_preserves_data(self) -> None:
        store = WorkspaceStore(self.db, self.files)
        project = store.create_project(ProjectState(name="Маяк"))

        reopened = WorkspaceStore(self.db, self.files)

        self.assertEqual(reopened.get_project(project["id"])["name"], "Маяк")
        self.assertEqual(self.user_version(), store_module.SCHEMA_VERSION)

    def test_failed_migration_rolls_back_schema_and_version(self) -> None:
        def failing_step(connection: sqlite3.Connection) -> None:
            connection.execute("CREATE TABLE partial_step (id INTEGER)")
            raise RuntimeError("сбой шага")

        with patch.dict(store_module._MIGRATIONS, {1: failing_step}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "сбой шага"):
                WorkspaceStore(self.db, self.files)

        self.assertEqual(self.user_version(), 0)
        self.assertNotIn("partial_step", self.table_names())

    def test_reject_newer_schema_without_overwriting_version(self) -> None:
        with closing(sqlite3.connect(self.db)) as connection:
            connection.execute("PRAGMA user_version = 99")
            connection.commit()

        with self.assertRaisesRegex(SchemaVersionError, "99"):
            WorkspaceStore(self.db, self.files)

        self.assertEqual(self.user_version(), 99)
        self.assertEqual(self.table_names(), set())

    def test_future_migration_runs_after_previous_step(self) -> None:
        applied: list[int] = []

        def migrate_to_2(connection: sqlite3.Connection) -> None:
            tables = {
                row[0]
                for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            self.assertIn("projects", tables, "шаг 2 выполнен до шага 1")
            connection.execute("CREATE TABLE future_step (id INTEGER PRIMARY KEY)")
            applied.append(2)

        with (
            patch.object(store_module, "SCHEMA_VERSION", 2),
            patch.dict(store_module._MIGRATIONS, {2: migrate_to_2}),
        ):
            WorkspaceStore(self.db, self.files)
            self.assertEqual(self.user_version(), 2)
            self.assertIn("future_step", self.table_names())
            self.assertEqual(applied, [2])

            WorkspaceStore(self.db, self.files)
            self.assertEqual(applied, [2])

    def test_private_modes_requested_for_files_and_directories(self) -> None:
        store = WorkspaceStore(self.db, self.files)
        with (
            patch.object(file_storage_module, "POSIX_PERMISSIONS", True),
            patch.object(file_storage_module.os, "chmod") as chmod,
        ):
            project = store.create_project(
                ProjectState(name="Права"),
                [Attachment("brief.txt", "text/plain", "текст".encode("utf-8"))],
            )

        calls = {(Path(call.args[0]), call.args[1]) for call in chmod.call_args_list}
        project_dir = (self.files / project["id"]).resolve()
        file_id = project["sources"][0]["fileId"]
        self.assertIn((project_dir, 0o700), calls)
        self.assertIn((project_dir / f"{file_id}.blob", 0o600), calls)

    def test_private_modes_are_best_effort_when_mount_rejects_chmod(self) -> None:
        # Тома Docker и bind-mount могут не поддерживать смену прав: запуск не должен падать.
        with (
            patch.object(file_storage_module, "POSIX_PERMISSIONS", True),
            patch.object(file_storage_module.os, "chmod", side_effect=PermissionError(1, "Operation not permitted")),
        ):
            store = WorkspaceStore(self.db, self.files)
            project = store.create_project(
                ProjectState(name="Права"),
                [Attachment("brief.txt", "text/plain", b"data")],
            )
        self.assertTrue(store.files_root.is_dir())
        self.assertTrue((self.files / project["id"]).is_dir())

    def test_attachment_file_is_usable_on_current_platform(self) -> None:
        store = WorkspaceStore(self.db, self.files)
        project = store.create_project(
            ProjectState(name="Права"),
            [Attachment("brief.txt", "text/plain", b"data")],
        )
        stored = store.get_file(project["id"], project["sources"][0]["fileId"])

        self.assertTrue(stored.path.is_file())
        self.assertTrue(os.access(stored.path, os.W_OK))
        if os.name == "nt":
            # os.chmod на Windows меняет только read-only; POSIX-биты не применяются.
            self.assertTrue(stored.path.stat().st_mode & stat.S_IREAD)
        else:
            self.assertEqual(stat.S_IMODE(stored.path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(stored.path.parent.stat().st_mode), 0o700)

    def test_failed_write_removes_empty_project_directory(self) -> None:
        store = WorkspaceStore(self.db, self.files)
        with patch.object(file_storage_module.os, "replace", side_effect=OSError("нет места")):
            with self.assertRaises(OSError):
                store.create_project(
                    ProjectState(name="Сбой"),
                    [Attachment("brief.txt", "text/plain", b"data")],
                )

        self.assertEqual(list(self.files.iterdir()), [])

    def test_failed_material_extraction_removes_empty_project_directory(self) -> None:
        store = WorkspaceStore(self.db, self.files)
        with patch.object(store_module, "extract_material", side_effect=ValueError("плохой материал")):
            with self.assertRaises(ValueError):
                store.create_project(
                    ProjectState(name="Сбой"),
                    [Attachment("brief.txt", "text/plain", b"data")],
                )

        self.assertEqual(list(self.files.iterdir()), [])

    def test_failed_add_source_removes_empty_project_directory(self) -> None:
        store = WorkspaceStore(self.db, self.files)
        project = store.create_project(ProjectState(name="Без вложений"))

        with self.assertRaises(RevisionConflict):
            store.add_source(
                project["id"],
                99,
                {"kind": "Встреча", "title": "Файл"},
                Attachment("brief.txt", "text/plain", b"data"),
            )

        self.assertEqual(list(self.files.iterdir()), [])

    def test_cost_is_migrated_to_integer_micros(self) -> None:
        with patch.object(store_module, "SCHEMA_VERSION", 1):
            store = WorkspaceStore(self.db, self.files)
        project = store.create_project(ProjectState(name="Старая схема"))
        with closing(sqlite3.connect(self.db)) as connection:
            connection.execute(
                """INSERT INTO model_attempts
                   (id, project_id, provider, model, prompt_version, status, started_at,
                    cost_amount, currency, cost_complete)
                   VALUES ('legacy', ?, 'test', 'fixture', 'v1', 'success',
                           '2026-12-21T10:00:00+00:00', 12.5, 'RUB', 1)""",
                (project["id"],),
            )
            connection.commit()

        reopened = WorkspaceStore(self.db, self.files)

        self.assertAlmostEqual(reopened.get_model_attempt("legacy")["cost_amount"], 12.5)
        with closing(sqlite3.connect(self.db)) as connection:
            self.assertEqual(
                connection.execute("SELECT cost_micros FROM model_attempts").fetchone()[0],
                12_500_000,
            )

    def test_orphan_attachment_is_collected_only_when_stale(self) -> None:
        store = WorkspaceStore(self.db, self.files)
        project = store.create_project(
            ProjectState(name="Файлы"), [Attachment("brief.txt", "text/plain", b"data")]
        )
        orphan = self.files / project["id"] / f"{'0' * 32}.blob"
        orphan.write_bytes(b"orphan")

        self.assertEqual(store.collect_orphan_files(min_age_seconds=3600), 0)

        old = time.time() - 7200
        os.utime(orphan, (old, old))
        self.assertEqual(store.collect_orphan_files(min_age_seconds=3600), 1)
        self.assertFalse(orphan.exists())
        stored = store.get_file(project["id"], project["sources"][0]["fileId"])
        self.assertTrue(stored.path.is_file())


if __name__ == "__main__":
    unittest.main()
