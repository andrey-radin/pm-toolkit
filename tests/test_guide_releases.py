"""Публикация руководств не теряет прежние выпуски при ошибке."""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pm_toolkit.guide_releases import GuideBuildError, GuideReleases
from pm_toolkit.schemas import ProjectState
from pm_toolkit.store import FileIntegrityError, FileNotFound, RevisionConflict, WorkspaceStore


class GuideReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = WorkspaceStore(root / "db.sqlite3", root / "files")
        self.project = self.store.create_project(ProjectState(name="Маяк", chapters=[
            {"name": "Вход", "role": "Редактор", "text": "Введите имя и пароль.",
             "screen": "", "shot": "", "pending": False}]))
        self.releases = GuideReleases(self.store)

    def tearDown(self):
        self.temp.cleanup()

    def render(self, command, **kwargs):
        source = Path(command[command.index("--content") + 1])
        self.assertEqual(json.loads(source.read_text(encoding="utf-8"))["title"], "Маяк")
        output = Path(command[command.index("--output-dir") + 1])
        output.mkdir()
        (output / "guide.docx").write_bytes(b"checked-docx")
        (output / "guide.pdf").write_bytes(b"checked-pdf")
        return subprocess.CompletedProcess(command, 0)

    def test_failure_keeps_previous_release_and_no_partial_publication(self):
        with patch("pm_toolkit.guide_releases.subprocess.run", side_effect=self.render):
            record = self.releases.build(self.project["id"], self.project["revision"])
        docx = self.releases.file(self.project["id"], record["id"], "docx")
        original = docx.read_bytes()
        with patch("pm_toolkit.guide_releases.subprocess.run", side_effect=subprocess.TimeoutExpired("build", 300)):
            with self.assertRaises(GuideBuildError):
                self.releases.build(self.project["id"], self.project["revision"])
        self.assertEqual([record], self.releases.list(self.project["id"]))
        self.assertEqual(original, docx.read_bytes())
        self.assertEqual(record["files"]["docx"]["sha256"], hashlib.sha256(original).hexdigest())
        docx.write_bytes(b"damaged")
        with self.assertRaises(FileIntegrityError):
            self.releases.file(self.project["id"], record["id"], "docx")

    def test_revision_and_path_scope(self):
        with self.assertRaises(RevisionConflict):
            self.releases.build(self.project["id"], 999)
        with self.assertRaises(FileNotFound):
            self.releases.file(self.project["id"], "../../private", "pdf")

    def test_legacy_bad_chapter_is_a_clean_error(self):
        with closing(sqlite3.connect(self.store.database_path)) as connection:
            state = json.loads(connection.execute("SELECT state_json FROM projects").fetchone()[0])
            state["chapters"] = [{"name": "Глава", "role": "Редактор", "text": 5}]
            connection.execute(
                "UPDATE projects SET state_json = ?", (json.dumps(state, ensure_ascii=False),)
            )
            connection.commit()

        with self.assertRaisesRegex(ValueError, "Глава содержит неверные поля"):
            self.releases.build(self.project["id"], self.project["revision"])

    def test_success_without_pdf_is_not_a_release(self):
        def incomplete(command, **kwargs):
            output = Path(command[command.index("--output-dir") + 1])
            output.mkdir()
            (output / "guide.docx").write_bytes(b"docx")
            return subprocess.CompletedProcess(command, 0)
        with patch("pm_toolkit.guide_releases.subprocess.run", side_effect=incomplete):
            with self.assertRaises(GuideBuildError):
                self.releases.build(self.project["id"], self.project["revision"])
        self.assertEqual([], self.releases.list(self.project["id"]))
