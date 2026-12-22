# <anchor7 module="pm_toolkit.app" layer="interface" domain="workspace" classifiers="LAYER-INTERFACE, DOMAIN-WORKSPACE" summary="Предоставляет локальный API для проектов, источников, оригиналов файлов и истории редакций.">
#   <invariant id="INV-FOUNDATION-API-001" requirement="REQ-FOUNDATION-001" checks="EXP-FOUNDATION-001,EXP-RESTORE-001" accepts="create_app" proof="log" logs="workspace.restored">EXP-FOUNDATION-001 через API можно создать проект, сохранить материалы, повторно открыть и восстановить редакцию</invariant>
#   <invariant id="INV-API-BODY-LIMIT-001" requirement="REQ-API-BODY-LIMIT-001" checks="EXP-API-BODY-LIMIT-001" accepts="RequestBodyLimitMiddleware,create_app" proof="manual">EXP-API-BODY-LIMIT-001 тело запроса сверх предела отклоняется с 413 до разбора формы или JSON</invariant>
# </anchor7>
"""FastAPI application for the local PM Toolkit workspace."""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import asdict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, AsyncIterator

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.types import ASGIApp, Receive, Scope, Send

from .schemas import (
    CreateSourceRequest,
    GuideRelease,
    ModelAttempt,
    ModelAttemptFinish,
    ModelAttemptStart,
    ModelAttemptStarted,
    ModelRunRequest,
    ModelRunResult,
    ProjectState,
    ProjectSummary,
    RestoreRevisionRequest,
    RevisionInfo,
    SaveProjectRequest,
)
from .store import (
    MAX_TOTAL_UPLOAD_BYTES,
    MAX_UPLOADS_PER_REQUEST,
    MAX_UPLOAD_BYTES,
    Attachment,
    AttemptNotFound,
    FileIntegrityError,
    FileNotFound,
    ProjectNotFound,
    RevisionConflict,
    SourceHistoryConflict,
    WorkspaceStore,
)
from .guide_releases import GuideBuildError, GuideReleases
from .model_runner import ModelConfigurationError, ModelBudgetError, ModelRunnerError, configuration_status, run_model

ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = ROOT / "prototype" / "dist"
# Один предел на всё тело запроса: 100 МиБ вложений плюс multipart, JSON состояния и запас.
MAX_REQUEST_BODY_BYTES = 128 * 1024 * 1024
# Интерфейс собирается в отдельные bundle.js и bundle.css. Mantine ставит inline-стили,
# поэтому style-src разрешает 'unsafe-inline', а скрипты остаются только свои.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "base-uri 'self'; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "form-action 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'"
)
PROJECT_FORM_FIELDS = frozenset({"state", "files"})
SOURCE_FORM_FIELDS = frozenset({"expected_revision", "kind", "title", "text", "occurredAt", "file"})


class _RequestBodyTooLarge(Exception):
    """Тело запроса превысило предел при чтении без Content-Length."""


class RequestBodyLimitMiddleware:
    """Отклоняет слишком большое тело до разбора формы или JSON."""

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_REQUEST_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        length = self._content_length(scope)
        if length is not None and length > self.max_bytes:
            await self._reject(send)
            return
        received = 0
        started = False

        async def limited_receive() -> dict:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _RequestBodyTooLarge
            return message

        async def tracked_send(message: dict) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except _RequestBodyTooLarge:
            if started:
                raise
            await self._reject(send)

    @staticmethod
    def _content_length(scope: Scope) -> int | None:
        for key, value in scope.get("headers", []):
            if key.lower() == b"content-length":
                try:
                    return int(value)
                except ValueError:
                    return None
        return None

    @staticmethod
    async def _reject(send: Send) -> None:
        response = JSONResponse(
            {"detail": "Тело запроса превышает допустимый размер"},
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )
        await response({"type": "http"}, None, send)  # type: ignore[arg-type]


def _default_store() -> WorkspaceStore:
    data_dir = Path(os.environ.get("PM_TOOLKIT_DATA_DIR", ROOT / ".data"))
    return WorkspaceStore(data_dir / "pm-toolkit.sqlite3", data_dir / "files")


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    if app.state.workspace_store is None:
        app.state.workspace_store = _default_store()
    try:
        removed = await asyncio.to_thread(app.state.workspace_store.collect_orphan_files)
        if removed:
            logging.getLogger(__name__).info("workspace.orphans_removed", extra={"count": removed})
    except Exception:
        logging.getLogger(__name__).warning("workspace.orphan_cleanup_failed", exc_info=True)
    yield


def _get_store(request: Request) -> WorkspaceStore:
    store = request.app.state.workspace_store
    if store is None:
        raise HTTPException(status_code=503, detail="Хранилище проекта ещё не запущено")
    return store


StoreDep = Annotated[WorkspaceStore, Depends(_get_store)]


async def _read_upload(upload: UploadFile) -> Attachment:
    chunks: list[bytes] = []
    total = 0
    while chunk := await upload.read(64 * 1024):
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Файл превышает ограничение 50 МиБ")
        chunks.append(chunk)
    return Attachment(
        name=upload.filename or "вложение.bin",
        content_type=upload.content_type or "application/octet-stream",
        content=b"".join(chunks),
    )


async def _read_uploads(uploads: list[UploadFile] | None) -> list[Attachment]:
    if not uploads:
        return []
    if len(uploads) > MAX_UPLOADS_PER_REQUEST:
        raise HTTPException(
            status_code=413,
            detail=f"За один раз можно загрузить не более {MAX_UPLOADS_PER_REQUEST} файлов",
        )
    attachments = []
    total = 0
    for upload in uploads:
        attachment = await _read_upload(upload)
        total += len(attachment.content)
        if total > MAX_TOTAL_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Общий размер файлов превышает 100 МиБ")
        attachments.append(attachment)
    return attachments


async def _reject_unknown_form_fields(request: Request, allowed: frozenset[str]) -> None:
    """Отклоняет лишние поля формы вместо их молчаливого игнорирования."""
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type not in {"multipart/form-data", "application/x-www-form-urlencoded"}:
        return
    form = await request.form()
    unknown = sorted(set(form.keys()) - allowed)
    if unknown:
        raise HTTPException(
            status_code=422,
            detail="Неизвестные поля формы: " + ", ".join(unknown),
        )


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail="Проект или вложение не найдено")


def create_app(store: WorkspaceStore | None = None, *, serve_ui: bool = True) -> FastAPI:
    app = FastAPI(title="PM Toolkit", version="0.1.0", lifespan=_lifespan)
    app.state.workspace_store = store
    app.add_middleware(RequestBodyLimitMiddleware, max_bytes=MAX_REQUEST_BODY_BYTES)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["localhost", "127.0.0.1", "testserver"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/api/health")
    def health(workspace: StoreDep) -> dict[str, bool]:
        """Готовность сервера: база и каталог вложений должны быть доступны."""
        return {"ok": workspace.ping()}

    @app.get("/api/projects", response_model=list[ProjectState] | list[ProjectSummary])
    def list_projects(
        workspace: StoreDep,
        summary: bool = False,
        limit: Annotated[int | None, Query(ge=1, le=1000)] = None,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> list[dict[str, object]]:
        if summary:
            return workspace.list_project_summaries(limit, offset)
        return workspace.list_projects(limit, offset)

    @app.post("/api/projects", response_model=ProjectState, status_code=status.HTTP_201_CREATED)
    async def create_project(
        request: Request,
        workspace: StoreDep,
        state_json: Annotated[str, Form(alias="state")],
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> dict[str, object]:
        await _reject_unknown_form_fields(request, PROJECT_FORM_FIELDS)
        try:
            state = ProjectState.model_validate_json(state_json)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Данные проекта не прошли проверку") from exc
        attachments = await _read_uploads(files)
        try:
            return await asyncio.to_thread(workspace.create_project, state, attachments)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/projects/{project_id}", response_model=ProjectState)
    def get_project(
        project_id: str,
        workspace: StoreDep,
    ) -> dict[str, object]:
        try:
            return workspace.get_project(project_id)
        except ProjectNotFound as exc:
            raise _not_found(exc) from exc

    @app.put("/api/projects/{project_id}", response_model=ProjectState)
    def save_project(
        project_id: str,
        payload: SaveProjectRequest,
        workspace: StoreDep,
    ) -> dict[str, object]:
        try:
            return workspace.save_project(project_id, payload.expected_revision, payload.state)
        except ProjectNotFound as exc:
            raise _not_found(exc) from exc
        except RevisionConflict as exc:
            raise HTTPException(
                status_code=409,
                detail="Проект изменился в другом окне. Перезагрузите его перед продолжением.",
            ) from exc
        except SourceHistoryConflict as exc:
            raise HTTPException(
                status_code=409,
                detail="Исходные материалы неизменяемы. Добавьте новую запись вместо изменения старой.",
            ) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/projects/{project_id}/sources", response_model=ProjectState)
    async def add_source(
        project_id: str,
        request: Request,
        workspace: StoreDep,
        expected_revision: Annotated[int, Form(ge=1)],
        kind: Annotated[str, Form(min_length=1, max_length=80)],
        title: Annotated[str, Form(min_length=1, max_length=200)],
        text: Annotated[str, Form(max_length=2_000_000)] = "",
        occurred_at: Annotated[str | None, Form(alias="occurredAt", max_length=64)] = None,
        file: Annotated[UploadFile | None, File()] = None,
    ) -> dict[str, object]:
        await _reject_unknown_form_fields(request, SOURCE_FORM_FIELDS)
        try:
            source_request = CreateSourceRequest(
                kind=kind,
                title=title,
                text=text,
                occurredAt=occurred_at,
            )
            attachment = await _read_upload(file) if file else None
            return await asyncio.to_thread(
                workspace.add_source,
                project_id,
                expected_revision,
                source_request.model_dump(mode="json", by_alias=True),
                attachment,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Материал не прошёл проверку") from exc
        except ProjectNotFound as exc:
            raise _not_found(exc) from exc
        except RevisionConflict as exc:
            raise HTTPException(status_code=409, detail="Проект изменился в другом окне. Перезагрузите его.") from exc
        except (SourceHistoryConflict, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/projects/{project_id}/files/{file_id}")
    def download_file(
        project_id: str,
        file_id: str,
        workspace: StoreDep,
    ) -> FileResponse:
        try:
            stored = workspace.get_file(project_id, file_id)
        except FileNotFound as exc:
            raise _not_found(exc) from exc
        except FileIntegrityError as exc:
            raise HTTPException(status_code=500, detail="Контрольная сумма вложения не совпадает") from exc
        return FileResponse(
            stored.path,
            media_type="application/octet-stream",
            filename=stored.name,
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/projects/{project_id}/history", response_model=list[RevisionInfo])
    def project_history(
        project_id: str,
        workspace: StoreDep,
    ) -> list[dict[str, object]]:
        try:
            return workspace.list_revisions(project_id)
        except ProjectNotFound as exc:
            raise _not_found(exc) from exc

    @app.post("/api/projects/{project_id}/history/{revision}/restore", response_model=ProjectState)
    def restore_revision(
        project_id: str,
        revision: int,
        payload: RestoreRevisionRequest,
        workspace: StoreDep,
    ) -> dict[str, object]:
        """Восстановить редакцию, сохранив добавленные позже источники, решения и свидетельства.

        Содержимое выбранной редакции возвращается, но добавочные коллекции
        объединяются с текущими записями: ничего из источников, решений,
        свидетельств по коду, вопросов, сверок объёма и проверок приёмки не
        удаляется. История смет, постановок и снимков тоже сохраняется.
        """
        try:
            restored = workspace.restore_revision(project_id, revision, payload.expected_revision)
            logging.getLogger(__name__).info("workspace.restored", extra={"revision": revision})
            return restored
        except ProjectNotFound as exc:
            raise _not_found(exc) from exc
        except RevisionConflict as exc:
            raise HTTPException(status_code=409, detail="Проект изменился в другом окне. Перезагрузите его.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/projects/{project_id}/model-attempts", status_code=status.HTTP_201_CREATED,
              response_model=ModelAttemptStarted)
    def begin_model_attempt(
        project_id: str,
        payload: ModelAttemptStart,
        workspace: StoreDep,
    ) -> dict[str, str]:
        try:
            attempt_id = workspace.start_model_attempt(
                project_id=project_id,
                provider=payload.provider,
                model=payload.model,
                prompt_version=payload.prompt_version,
                task_id=payload.task_id,
            )
        except ProjectNotFound as exc:
            raise _not_found(exc) from exc
        return {"attempt_id": attempt_id}

    @app.get("/api/projects/{project_id}/model-attempts", response_model=list[ModelAttempt])
    def model_attempt_history(project_id: str, workspace: StoreDep) -> list[dict]:
        try:
            return workspace.list_model_attempts(project_id)
        except ProjectNotFound as exc:
            raise _not_found(exc) from exc

    @app.post("/api/projects/{project_id}/model-attempts/{attempt_id}/finish", response_model=ModelAttempt)
    def end_model_attempt(
        project_id: str,
        attempt_id: str,
        payload: ModelAttemptFinish,
        workspace: StoreDep,
    ) -> dict[str, object]:
        if payload.cost_complete and (payload.cost_amount is None or not payload.currency):
            raise HTTPException(
                status_code=422,
                detail="Полная стоимость требует суммы и валюты",
            )
        try:
            existing = workspace.get_model_attempt(attempt_id)
            if existing["project_id"] != project_id:
                raise HTTPException(status_code=404, detail="Попытка не найдена")
            return workspace.finish_model_attempt(
                attempt_id,
                status=payload.status,
                input_tokens=payload.input_tokens,
                output_tokens=payload.output_tokens,
                cost_amount=payload.cost_amount,
                currency=payload.currency,
                cost_complete=payload.cost_complete,
                error_code=payload.error_code,
            )
        except AttemptNotFound as exc:
            raise HTTPException(status_code=404, detail="Попытка не найдена") from exc
        except ProjectNotFound as exc:
            raise _not_found(exc) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/model-status")
    def model_status() -> dict:
        return configuration_status()

    @app.post("/api/projects/{project_id}/model-runs", response_model=ModelRunResult)
    async def model_run(project_id: str, payload: ModelRunRequest, workspace: StoreDep) -> dict:
        try:
            await asyncio.to_thread(workspace.get_project, project_id)
            result = await run_model(workspace, project_id, task=payload.task,
                                     text=payload.text, task_id=payload.task_id)
            return asdict(result)
        except ProjectNotFound as exc:
            raise _not_found(exc) from exc
        except ModelConfigurationError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except (ValueError, ModelBudgetError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ModelRunnerError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.get("/api/projects/{project_id}/guide-releases", response_model=list[GuideRelease])
    def guide_releases(project_id: str, workspace: StoreDep) -> list[dict]:
        try:
            return GuideReleases(workspace).list(project_id)
        except ProjectNotFound as exc:
            raise _not_found(exc) from exc

    @app.post("/api/projects/{project_id}/guide-releases", status_code=201, response_model=GuideRelease)
    def build_guide_release(project_id: str, payload: RestoreRevisionRequest, workspace: StoreDep) -> dict:
        try:
            return GuideReleases(workspace).build(project_id, payload.expected_revision)
        except ProjectNotFound as exc:
            raise _not_found(exc) from exc
        except RevisionConflict as exc:
            raise HTTPException(status_code=409, detail="Дождитесь сохранения проекта и повторите выпуск") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except GuideBuildError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/projects/{project_id}/guide-releases/{release_id}/{extension}")
    def download_guide_release(project_id: str, release_id: str, extension: str, workspace: StoreDep) -> FileResponse:
        try:
            path = GuideReleases(workspace).file(project_id, release_id, extension)
        except (ProjectNotFound, FileNotFound) as exc:
            raise _not_found(exc) from exc
        except FileIntegrityError as exc:
            raise HTTPException(status_code=409, detail="Контрольная сумма выпуска не совпадает") from exc
        return FileResponse(path, filename=f"Руководство-{release_id}.{extension}")

    if serve_ui and STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="ui")
    return app


app = create_app()
