# <anchor7 module="pm_toolkit.guide_releases" layer="application" domain="workspace" classifiers="LAYER-APPLICATION, DOMAIN-WORKSPACE" summary="Собирает из сохранённого проекта отдельные неизменяемые выпуски DOCX и PDF.">
#   <invariant id="INV-GUIDE-RELEASE-001" requirement="REQ-CLOSEOUT-001" checks="EXP-CLOSEOUT-001" accepts="GuideReleases,GuideBuildError" proof="manual">EXP-CLOSEOUT-001 сбой сборки не публикует частичный выпуск; скачивание проверяет контрольную сумму.</invariant>
# </anchor7>
"""Выпуск руководства из зафиксированной редакции проекта."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from uuid import uuid4

from .schemas import Chapter, utc_now
from .store import FileIntegrityError, FileNotFound, RevisionConflict, WorkspaceStore

ROOT = Path(__file__).resolve().parents[2]
IDENTIFIER = re.compile(r"^[0-9a-f]{32}$")


class GuideBuildError(RuntimeError):
    """Готовый проверенный выпуск не получен."""


class GuideReleases:
    def __init__(self, store: WorkspaceStore):
        self.store = store
        self.root = store.files_root.parent / "guide-releases"

    def _project_dir(self, project_id: str) -> Path:
        self.store.get_project(project_id)
        if not IDENTIFIER.fullmatch(project_id):
            raise ValueError("Неверный идентификатор проекта")
        return self.root / project_id

    def list(self, project_id: str) -> list[dict]:
        directory = self._project_dir(project_id)
        records = []
        if directory.exists():
            for path in directory.glob("*/release.json"):
                if IDENTIFIER.fullmatch(path.parent.name):
                    records.append(json.loads(path.read_text(encoding="utf-8")))
        return sorted(records, key=lambda record: record["created_at"], reverse=True)

    def build(self, project_id: str, expected_revision: int) -> dict:
        directory = self._project_dir(project_id)
        project = self.store.get_project(project_id)
        if project["revision"] != expected_revision:
            raise RevisionConflict
        try:
            chapters = [Chapter.model_validate(item) for item in project.get("chapters") or []]
        except ValueError as exc:
            raise ValueError("Глава содержит неверные поля") from exc
        if not chapters or any(not chapter.name.strip() or not chapter.text.strip()
                               or not chapter.role.strip() for chapter in chapters):
            raise ValueError("Заполните названия, роли и содержание всех глав")
        if any(chapter.pending for chapter in chapters):
            raise ValueError("Сначала проверьте главы, отмеченные для пересъёмки")
        runner = Path(__file__).resolve().parent / "guide_builder" / "workspace.py"
        if not runner.is_file():
            raise GuideBuildError("Сборщик руководств не установлен")
        blocks = []
        for chapter in chapters:
            blocks.append({"h1": {"text": chapter.name, "page_break": False}})
            blocks.append({"body": "Роль: " + chapter.role})
            blocks.extend({"body": line} for line in chapter.text.splitlines() if line.strip())
        manifest = {"title": project["name"], "content": blocks}
        release_id = uuid4().hex
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".build-", dir=directory) as temporary:
            work = Path(temporary)
            source = work / "content.json"
            source.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            output = work / "output"
            command = [sys.executable, str(runner), "--content", str(source), "--output-dir", str(output)]
            template = os.environ.get("PM_TOOLKIT_GUIDE_TEMPLATE")
            if template:
                command.extend(["--template", template])
            try:
                result = subprocess.run(command, capture_output=True, timeout=300,
                                        env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise GuideBuildError("Не удалось завершить сборку. Проверьте доступность LibreOffice.") from exc
            if result.returncode:
                # Вывод сборщика может содержать локальные пути и исходный текст.
                logging.getLogger(__name__).error("guide.build_failed: %s", result.stderr.decode("utf-8", errors="replace")[-4000:])
                raise GuideBuildError("Сборщик отклонил документ. Проверьте шаблон и LibreOffice.")
            files = {}
            for extension in ("docx", "pdf"):
                path = output / f"guide.{extension}"
                if not path.is_file() or path.stat().st_size == 0:
                    raise GuideBuildError("Сборщик не создал полный комплект DOCX и PDF")
                files[extension] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                                    "size": path.stat().st_size}
            record = {"id": release_id, "project_id": project_id, "revision": expected_revision,
                      "created_at": utc_now(), "chapters": len(chapters), "files": files,
                      "notes": ["Выпуск содержит текст глав. Изображения из учебной пересъёмки не включаются."]}
            (output / "source.json").write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
            (output / "release.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            output.rename(directory / release_id)
        return record

    def file(self, project_id: str, release_id: str, extension: str) -> Path:
        directory = self._project_dir(project_id)
        if not IDENTIFIER.fullmatch(release_id) or extension not in {"docx", "pdf"}:
            raise FileNotFound
        base = directory / release_id
        try:
            record = json.loads((base / "release.json").read_text(encoding="utf-8"))
            path = base / f"guide.{extension}"
            if hashlib.sha256(path.read_bytes()).hexdigest() != record["files"][extension]["sha256"]:
                raise FileIntegrityError
        except (OSError, KeyError, ValueError) as exc:
            raise FileNotFound from exc
        return path
