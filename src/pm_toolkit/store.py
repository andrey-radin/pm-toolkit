# <anchor7 module="pm_toolkit.store" layer="infrastructure" domain="workspace" classifiers="LAYER-INFRASTRUCTURE, DOMAIN-WORKSPACE" summary="Связывает проекты, неизменяемые исходники, редакции и попытки через локальный SQLite и отдельные файлы проекта.">
#   <invariant id="INV-FOUNDATION-STORE-001" requirement="REQ-FOUNDATION-001" checks="EXP-FOUNDATION-001,EXP-CREATE-001" accepts="WorkspaceStore,ProjectNotFound,RevisionConflict,SourceHistoryConflict,SchemaVersionError" proof="log" logs="workspace.created">EXP-FOUNDATION-001 версии изолированы по project_id, исходники добавляются, а оригиналы проверяются по SHA-256</invariant>
#   <invariant id="INV-OFFER-STORE-001" requirement="REQ-OFFER-001" checks="EXP-OFFER-001" accepts="WorkspaceStore" proof="log" logs="offer.history_preserved">EXP-OFFER-001 ранее сохранённые предложения допускают только добавление отметки согласования</invariant>
#   <invariant id="INV-CHOICE-STORE-001" requirement="REQ-CHOICE-001" checks="EXP-CHOICE-001" accepts="WorkspaceStore" proof="manual">EXP-CHOICE-001 при сохранении выбор добавляется к истории с актуальным ответом</invariant>
#   <invariant id="INV-CODE-EVIDENCE-STORE-001" requirement="REQ-CODE-EVIDENCE-001" checks="EXP-CODE-EVIDENCE-001" accepts="WorkspaceStore" proof="manual">EXP-CODE-EVIDENCE-001 свидетельства по коду добавляются, но существующие не подменяются</invariant>
#   <invariant id="INV-PAGES-STORE-001" requirement="REQ-PAGES-001" checks="EXP-PAGES-001" accepts="WorkspaceStore" proof="manual">EXP-PAGES-001 сохранённые снимки остаются доступны при смене редакции</invariant>
#   <invariant id="INV-STORE-RESTORE-001" requirement="REQ-STORE-RESTORE-001" checks="EXP-STORE-RESTORE-001" accepts="WorkspaceStore" proof="manual">EXP-STORE-RESTORE-001 восстановление сохраняет добавочные источники, решения, свидетельства, вопросы, сверки и проверки</invariant>
#   <invariant id="INV-PATH-SCOPE-001" requirement="REQ-PATH-SCOPE-001" checks="EXP-PATH-SCOPE-001" accepts="WorkspaceStore" proof="manual">EXP-PATH-SCOPE-001 вложение пишется только в каталог существующего проекта с id из 32 hex-знаков внутри files_root</invariant>
# </anchor7>
"""SQLite project registry with project-scoped immutable file storage.

Файлы вложений хранит FileStorage из file_storage.py, журнал попыток модели -
model_attempts.py, правила слияния редакций - state_merge.py. Схема базы
обновляется пошаговыми миграциями из ``_MIGRATIONS``.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence
from uuid import uuid4

from . import model_attempts
from .file_storage import (
    MAX_TOTAL_UPLOAD_BYTES,
    MAX_UPLOADS_PER_REQUEST,
    MAX_UPLOAD_BYTES,
    Attachment,
    FileIntegrityError,
    FileNotFound,
    FileStorage,
    StoredFile,
)
from .materials import extract_material
from .model_attempts import AttemptNotFound
from .schemas import ProjectState, SourceState, utc_now
from .state_merge import merge_by_key, merge_decisions, merge_questions, merge_scope_reviews

SCHEMA_VERSION = 2


class ProjectNotFound(Exception):
    """The requested project is not in the local registry."""


class RevisionConflict(Exception):
    """A client tried to overwrite a newer project revision."""


class SourceHistoryConflict(Exception):
    """Previously captured source material must remain unchanged."""


class SchemaVersionError(RuntimeError):
    """The database schema was written by a newer version of PM Toolkit."""


def _migrate_to_1(connection: sqlite3.Connection) -> None:
    """Создаёт начальную схему реестра проектов, редакций, файлов и попыток."""
    statements = (
        """
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            revision INTEGER NOT NULL,
            state_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS project_revisions (
            project_id TEXT NOT NULL REFERENCES projects(id),
            revision INTEGER NOT NULL,
            state_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (project_id, revision)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS project_files (
            project_id TEXT NOT NULL REFERENCES projects(id),
            file_id TEXT NOT NULL,
            relative_path TEXT NOT NULL,
            original_name TEXT NOT NULL,
            content_type TEXT NOT NULL,
            size INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (project_id, file_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS model_attempts (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            task_id TEXT,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            duration_ms INTEGER,
            input_tokens INTEGER,
            output_tokens INTEGER,
            cost_amount REAL,
            currency TEXT,
            cost_complete INTEGER NOT NULL DEFAULT 0,
            error_code TEXT
        )
        """,
        """
        CREATE INDEX IF NOT EXISTS ix_model_attempts_project_started
            ON model_attempts(project_id, started_at)
        """,
    )
    for statement in statements:
        connection.execute(statement)


# Каждый шаг поднимает схему на одну версию; ключ совпадает с целевой user_version.
def _migrate_to_2(connection: sqlite3.Connection) -> None:
    """Хранит стоимость попытки модели целыми микроединицами валюты."""
    connection.execute(
        """
        CREATE TABLE model_attempts_v2 (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            task_id TEXT,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            duration_ms INTEGER,
            input_tokens INTEGER,
            output_tokens INTEGER,
            cost_micros INTEGER,
            currency TEXT,
            cost_complete INTEGER NOT NULL DEFAULT 0,
            error_code TEXT
        )
        """
    )
    connection.execute(
        """INSERT INTO model_attempts_v2
           (id, project_id, task_id, provider, model, prompt_version, status, started_at, finished_at,
            duration_ms, input_tokens, output_tokens, cost_micros, currency, cost_complete, error_code)
           SELECT id, project_id, task_id, provider, model, prompt_version, status, started_at, finished_at,
            duration_ms, input_tokens, output_tokens,
            CASE WHEN cost_amount IS NULL THEN NULL
                 ELSE CAST(ROUND(cost_amount * 1000000) AS INTEGER) END,
            currency, cost_complete, error_code
           FROM model_attempts"""
    )
    connection.execute("DROP TABLE model_attempts")
    connection.execute("ALTER TABLE model_attempts_v2 RENAME TO model_attempts")
    connection.execute(
        """CREATE INDEX ix_model_attempts_project_started
           ON model_attempts(project_id, started_at)"""
    )


_MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {
    1: _migrate_to_1,
    2: _migrate_to_2,
}


class WorkspaceStore:
    def __init__(self, database_path: Path, files_root: Path) -> None:
        self.database_path = Path(database_path)
        self.files = FileStorage(files_root)
        self.files_root = self.files.root
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def initialize(self) -> None:
        with self._connection() as connection:
            current = connection.execute("PRAGMA user_version").fetchone()[0]
            if current > SCHEMA_VERSION:
                raise SchemaVersionError(
                    f"Схема базы данных версии {current} новее поддерживаемой версии "
                    f"{SCHEMA_VERSION}: обновите PM Toolkit"
                )
            connection.execute("PRAGMA journal_mode = WAL")
            for target in range(current + 1, SCHEMA_VERSION + 1):
                migration = _MIGRATIONS[target]
                connection.execute("BEGIN IMMEDIATE")
                try:
                    migration(connection)
                    connection.execute(f"PRAGMA user_version = {int(target)}")
                    connection.commit()
                except BaseException:
                    connection.rollback()
                    raise

    @staticmethod
    def _json(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)

    @staticmethod
    def _state_dict(value: ProjectState | dict[str, Any]) -> dict[str, Any]:
        state = value if isinstance(value, ProjectState) else ProjectState.model_validate(value)
        return state.model_dump(mode="json", by_alias=True)

    def _ensure_project(self, project_id: str) -> None:
        with self._connection() as connection:
            row = connection.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            raise ProjectNotFound(project_id)

    def create_project(
        self,
        state: ProjectState | dict[str, Any],
        attachments: Sequence[Attachment] = (),
    ) -> dict[str, Any]:
        self.files.check_batch(attachments)
        project_id = uuid4().hex
        now = utc_now()
        payload = self._state_dict(state)
        payload["id"] = project_id
        payload["revision"] = 1
        payload["createdAt"] = now
        payload["updatedAt"] = now
        sources = []
        for raw in payload.get("sources", []):
            source = SourceState.model_validate(raw)
            if source.extraction or source.file_id:
                raise ValueError('Добавьте оригинал отдельным вложением.')
            sources.append(source.model_dump(mode="json", by_alias=True))
        payload["sources"] = sources

        stored_files: list[tuple[dict[str, Any], Path]] = []
        try:
            for attachment in attachments:
                metadata, path = self.files.prepare(project_id, attachment)
                stored_files.append((metadata, path))
                text, report = extract_material(metadata['original_name'], attachment.content)
                source = SourceState(
                    id=uuid4().hex,
                    kind="Документ клиента",
                    title=metadata["original_name"][:200],
                    text=text,
                    extraction=report,
                    fileId=metadata["file_id"],
                    fileName=metadata["original_name"],
                    mimeType=metadata["content_type"],
                    size=metadata["size"],
                    sha256=metadata["sha256"],
                )
                payload["sources"].append(source.model_dump(mode="json", by_alias=True))
            state_json = self._json(payload)
            with self._transaction() as connection:
                connection.execute(
                    "INSERT INTO projects(id, revision, state_json, created_at, updated_at) VALUES (?, 1, ?, ?, ?)",
                    (project_id, state_json, now, now),
                )
                connection.execute(
                    "INSERT INTO project_revisions(project_id, revision, state_json, created_at) VALUES (?, 1, ?, ?)",
                    (project_id, state_json, now),
                )
                for metadata, _ in stored_files:
                    self._insert_file(connection, project_id, metadata)
        except BaseException:
            for _, path in stored_files:
                self.files.discard(path)
            raise
        logging.getLogger(__name__).info("workspace.created", extra={"project_id": project_id})
        return payload

    @staticmethod
    def _insert_file(connection: sqlite3.Connection, project_id: str, metadata: dict[str, Any]) -> None:
        connection.execute(
            """INSERT INTO project_files
               (project_id, file_id, relative_path, original_name, content_type, size, sha256, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                project_id,
                metadata["file_id"],
                metadata["relative_path"],
                metadata["original_name"],
                metadata["content_type"],
                metadata["size"],
                metadata["sha256"],
                metadata["created_at"],
            ),
        )

    @staticmethod
    def _page(limit: int | None, offset: int) -> tuple[str, tuple[int, ...]]:
        if limit is not None:
            return " LIMIT ? OFFSET ?", (limit, offset)
        if offset:
            return " LIMIT -1 OFFSET ?", (offset,)
        return "", ()

    def list_projects(self, limit: int | None = None, offset: int = 0) -> list[dict[str, Any]]:
        page, params = self._page(limit, offset)
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT state_json FROM projects ORDER BY updated_at DESC, created_at, id" + page,
                params,
            ).fetchall()
        return [json.loads(row["state_json"]) for row in rows]

    def list_project_summaries(self, limit: int | None = None, offset: int = 0) -> list[dict[str, Any]]:
        """Краткий список читает из JSON только нужные поля, не разбирая проект целиком."""
        page, params = self._page(limit, offset)
        with self._connection() as connection:
            rows = connection.execute(
                """SELECT id,
                          COALESCE(json_extract(state_json, '$.name'), id) AS name,
                          revision,
                          COALESCE(json_array_length(state_json, '$.questions'), 0) AS questions,
                          COALESCE(json_array_length(state_json, '$.sources'), 0) AS sources,
                          COALESCE(json_extract(state_json, '$.updatedAt'), updated_at) AS updatedAt
                   FROM projects ORDER BY updated_at DESC, created_at, id""" + page,
                params,
            ).fetchall()
        return [dict(row) for row in rows]

    def get_project(self, project_id: str) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute("SELECT state_json FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            raise ProjectNotFound(project_id)
        return json.loads(row["state_json"])

    def save_project(
        self,
        project_id: str,
        expected_revision: int,
        value: ProjectState | dict[str, Any],
    ) -> dict[str, Any]:
        payload = self._state_dict(value)
        if payload.get("id") not in (None, "", project_id):
            raise ValueError("Идентификатор проекта в запросе не совпадает с адресом")

        with self._transaction() as connection:
            row = connection.execute(
                "SELECT revision, state_json, created_at FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
            if row is None:
                raise ProjectNotFound(project_id)
            if row["revision"] != expected_revision:
                raise RevisionConflict(project_id)

            current = json.loads(row["state_json"])
            snapshots = current.get("snapshots", [])
            if payload["snapshots"][:len(snapshots)] != snapshots:
                raise ValueError("Сохранённый снимок нельзя заменить или удалить")
            old_cards = current.get("decisions", [])
            # В старых редакциях у выбора было только текстовое основание.
            for old_card in old_cards:
                for choice in old_card["history"]:
                    choice.setdefault("sourceId", "")
            cards = payload["decisions"]
            if len(cards) < len(old_cards):
                raise ValueError("История решений должна сохраниться")
            for i, card in enumerate(cards):
                previous_card = old_cards[i] if i < len(old_cards) else None
                count = len(previous_card["history"]) if previous_card else 0
                if previous_card and {**card, "history": card["history"][:count]} != previous_card:
                    raise ValueError("Изменение решения добавляется новой записью")
                question = payload["questions"][card["question"]]
                if any(entry["answer"] != question.get("answer") for entry in card["history"][count:]):
                    raise ValueError("Проверьте ответ на вопрос перед фиксацией выбора")
            old_evidence = current.get("codeEvidence", [])
            evidence = payload["codeEvidence"]
            if evidence[:len(old_evidence)] != old_evidence:
                raise ValueError("Сохранённое свидетельство нельзя заменить или удалить")
            for item in evidence[len(old_evidence):]:
                refs = {payload[key].strip() for key in ("base", "head")}
                if item["repo"] != payload["repo"].strip() or len(refs) != 2 or item["ref"] not in refs:
                    raise ValueError("Свидетельство должно относиться к одной из выбранных версий")
            previous = current.get("versions", [])
            versions = payload.get("versions", [])
            if len(versions) < len(previous):
                raise ValueError("Нельзя удалить сохранённую редакцию сметы")
            for old, new in zip(previous, versions):
                candidate = new.copy()
                if "approvedAt" not in old and "approvedAt" in candidate:
                    stamp = candidate.pop("approvedAt")
                    if not isinstance(stamp, str) or not stamp.strip():
                        raise ValueError("Укажите дату согласования")
                if candidate != old:
                    raise ValueError("Смета уже сохранена. Создайте новую редакцию")
            old_sources = [dict(source, extraction=source.get('extraction')) for source in current.get('sources', [])]
            new_sources = payload.get("sources", [])
            if new_sources[: len(old_sources)] != old_sources or len(new_sources) < len(old_sources):
                raise SourceHistoryConflict(project_id)
            old_ids = {source["id"] for source in old_sources}
            new_ids = [source["id"] for source in new_sources]
            if len(set(new_ids)) != len(new_ids) or any(source_id in old_ids for source_id in new_ids[len(old_sources) :]):
                raise SourceHistoryConflict(project_id)
            if any(source.get("fileId") or source.get('extraction') for source in new_sources[len(old_sources) :]):
                raise SourceHistoryConflict(project_id)

            now = utc_now()
            next_revision = row["revision"] + 1
            payload["id"] = project_id
            payload["revision"] = next_revision
            payload["createdAt"] = current.get("createdAt") or row["created_at"]
            payload["updatedAt"] = now
            state_json = self._json(payload)
            connection.execute(
                "INSERT INTO project_revisions(project_id, revision, state_json, created_at) VALUES (?, ?, ?, ?)",
                (project_id, next_revision, state_json, now),
            )
            connection.execute(
                "UPDATE projects SET revision = ?, state_json = ?, updated_at = ? WHERE id = ?",
                (next_revision, state_json, now, project_id),
            )
        if previous:
            logging.getLogger(__name__).info("offer.history_preserved", extra={"count": len(previous)})
        return payload

    def add_source(
        self,
        project_id: str,
        expected_revision: int,
        source_data: dict[str, Any],
        attachment: Attachment | None = None,
    ) -> dict[str, Any]:
        source = SourceState.model_validate(source_data)
        metadata: dict[str, Any] | None = None
        file_path: Path | None = None
        if attachment is not None:
            self._ensure_project(project_id)
            text, report = extract_material(attachment.name, attachment.content, source.text)
            metadata, file_path = self.files.prepare(project_id, attachment)
            source = source.model_copy(
                update={
                    'text': text,
                    'extraction': report,
                    "file_id": metadata["file_id"],
                    "file_name": metadata["original_name"],
                    "mime_type": metadata["content_type"],
                    "size": metadata["size"],
                    "sha256": metadata["sha256"],
                }
            )
        try:
            with self._transaction() as connection:
                row = connection.execute(
                    "SELECT revision, state_json FROM projects WHERE id = ?", (project_id,)
                ).fetchone()
                if row is None:
                    raise ProjectNotFound(project_id)
                if row["revision"] != expected_revision:
                    raise RevisionConflict(project_id)
                current = json.loads(row["state_json"])
                if any(item.get("id") == source.id for item in current.get("sources", [])):
                    raise SourceHistoryConflict(project_id)
                current.setdefault("sources", []).append(source.model_dump(mode="json", by_alias=True))
                now = utc_now()
                revision = row["revision"] + 1
                current["revision"] = revision
                current["updatedAt"] = now
                state_json = self._json(current)
                if metadata is not None:
                    self._insert_file(connection, project_id, metadata)
                connection.execute(
                    "INSERT INTO project_revisions(project_id, revision, state_json, created_at) VALUES (?, ?, ?, ?)",
                    (project_id, revision, state_json, now),
                )
                connection.execute(
                    "UPDATE projects SET revision = ?, state_json = ?, updated_at = ? WHERE id = ?",
                    (revision, state_json, now, project_id),
                )
            return current
        except BaseException:
            if file_path is not None:
                self.files.discard(file_path)
            raise

    def get_file(self, project_id: str, file_id: str) -> StoredFile:
        with self._connection() as connection:
            row = connection.execute(
                """SELECT relative_path, original_name, sha256 FROM project_files
                   WHERE project_id = ? AND file_id = ?""",
                (project_id, file_id),
            ).fetchone()
        if row is None:
            raise FileNotFound(file_id)
        path = self.files.verify(row["relative_path"], row["sha256"])
        return StoredFile(path, row["original_name"], row["sha256"])

    def collect_orphan_files(self, *, min_age_seconds: int = 24 * 60 * 60) -> int:
        """Удаляет вложения без записи в реестре, только если они старше порога."""
        with self._connection() as connection:
            known = {row[0] for row in connection.execute("SELECT relative_path FROM project_files")}
        return self.files.collect_orphans(known, min_age_seconds=min_age_seconds)

    def ping(self) -> bool:
        """Проверяет доступность базы и каталога вложений для healthcheck."""
        with self._connection() as connection:
            connection.execute("SELECT 1").fetchone()
        return self.files.root.is_dir()

    def list_revisions(self, project_id: str) -> list[dict[str, Any]]:
        with self._connection() as connection:
            exists = connection.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone()
            if exists is None:
                raise ProjectNotFound(project_id)
            rows = connection.execute(
                """SELECT revision, created_at FROM project_revisions
                   WHERE project_id = ? ORDER BY revision DESC""",
                (project_id,),
            ).fetchall()
        return [{"revision": row["revision"], "createdAt": row["created_at"]} for row in rows]

    def restore_revision(self, project_id: str, revision: int, expected_revision: int) -> dict[str, Any]:
        """Восстанавливает редакцию, сохраняя записи, добавленные после неё.

        Содержимое выбранной редакции становится основой. Добавочные коллекции
        объединяются с текущим состоянием: sources, codeEvidence и checks по id или
        ключу, questions по позиции (новые вопросы остаются в хвосте), decisions по
        номеру вопроса (остаётся карточка с более длинной историей), scopeReviews по
        редакции и пункту (более позднее решение важнее). versions, tasks и snapshots
        берутся из текущего состояния, как и раньше, потому что история смет,
        постановок и снимков не удаляется. scopeVersion не уменьшается. Остальные
        поля возвращаются к выбранной редакции.
        """
        with self._transaction() as connection:
            current_row = connection.execute(
                "SELECT revision, state_json FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
            if current_row is None:
                raise ProjectNotFound(project_id)
            if current_row["revision"] != expected_revision:
                raise RevisionConflict(project_id)
            target = connection.execute(
                """SELECT state_json FROM project_revisions
                   WHERE project_id = ? AND revision = ?""",
                (project_id, revision),
            ).fetchone()
            if target is None:
                raise ProjectNotFound(f"{project_id}:{revision}")
            state = json.loads(target["state_json"])
            current = json.loads(current_row["state_json"])
            state["versions"] = current.get("versions", [])
            state["tasks"] = current.get("tasks", [])
            state["snapshots"] = current.get("snapshots", [])
            state["sources"] = merge_by_key(
                state.get("sources", []), current.get("sources", []), "id"
            )
            state["codeEvidence"] = merge_by_key(
                state.get("codeEvidence", []), current.get("codeEvidence", []), "id"
            )
            state["checks"] = merge_by_key(
                state.get("checks", []), current.get("checks", []), "key"
            )
            state["questions"] = merge_questions(
                state.get("questions", []), current.get("questions", [])
            )
            state["decisions"] = merge_decisions(
                state.get("decisions", []), current.get("decisions", [])
            )
            state["scopeReviews"] = merge_scope_reviews(
                state.get("scopeReviews", {}), current.get("scopeReviews", {})
            )
            state["scopeVersion"] = max(
                int(state.get("scopeVersion", 0)), int(current.get("scopeVersion", 0))
            )
            try:
                ProjectState.model_validate(state)
            except ValueError as exc:
                raise ValueError("Восстановленная редакция не прошла проверку") from exc
            now = utc_now()
            next_revision = current_row["revision"] + 1
            state["revision"] = next_revision
            state["updatedAt"] = now
            state_json = self._json(state)
            connection.execute(
                "INSERT INTO project_revisions(project_id, revision, state_json, created_at) VALUES (?, ?, ?, ?)",
                (project_id, next_revision, state_json, now),
            )
            connection.execute(
                "UPDATE projects SET revision = ?, state_json = ?, updated_at = ? WHERE id = ?",
                (next_revision, state_json, now, project_id),
            )
        return state

    def start_model_attempt(
        self,
        project_id: str,
        provider: str,
        model: str,
        prompt_version: str,
        task_id: str | None = None,
    ) -> str:
        self.get_project(project_id)
        with self._transaction() as connection:
            attempt_id = model_attempts.start(
                connection, project_id, provider, model, prompt_version, task_id
            )
        return attempt_id

    def finish_model_attempt(
        self,
        attempt_id: str,
        *,
        status: str,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cost_amount: float | None = None,
        currency: str | None = None,
        cost_complete: bool = False,
        error_code: str | None = None,
    ) -> dict[str, Any]:
        with self._transaction() as connection:
            return model_attempts.finish(
                connection,
                attempt_id,
                status=status,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_amount=cost_amount,
                currency=currency,
                cost_complete=cost_complete,
                error_code=error_code,
            )

    def list_model_attempts(self, project_id: str) -> list[dict[str, Any]]:
        self.get_project(project_id)
        with self._connection() as connection:
            return model_attempts.history(connection, project_id)

    def get_model_attempt(self, attempt_id: str) -> dict[str, Any]:
        with self._connection() as connection:
            return model_attempts.find(connection, attempt_id)
