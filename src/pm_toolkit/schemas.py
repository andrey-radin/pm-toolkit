# <anchor7 module="pm_toolkit.schemas" layer="contract" domain="workspace" classifiers="LAYER-CONTRACT, DOMAIN-WORKSPACE" summary="Проверяет входные данные проектов, исходников, встреч и попыток по ограниченному контракту API.">
#   <invariant id="INV-FOUNDATION-SCHEMA-001" requirement="REQ-FOUNDATION-001" checks="EXP-FOUNDATION-001,EXP-TIMESTAMP-001" accepts="utc_now,SourceState,ProjectState,CreateSourceRequest,SaveProjectRequest,RestoreRevisionRequest,ProjectSummary,Chapter,GuideRelease,GuideReleaseFile,RevisionInfo" proof="log" logs="workspace.invalid_timestamp">EXP-FOUNDATION-001 некорректные имена и отметки времени не принимаются как изменения проекта</invariant>
#   <invariant id="INV-MODEL-SCHEMA-001" requirement="REQ-MODEL-LOG-001" checks="EXP-MODEL-LOG-001,EXP-PROMPT-001" accepts="ModelAttemptStart,ModelAttemptFinish,ModelRunRequest,ModelAttempt,ModelAttemptStarted,ModelRunResult,ModelRunUsage" proof="log" logs="model.attempt_validated">EXP-MODEL-LOG-001 запрос начала попытки содержит версию задания, завершение содержит результат</invariant>
#   <invariant id="INV-SCOPE-SCHEMA-001" requirement="REQ-SCOPE-001" checks="EXP-SCOPE-001" accepts="ScopeDecision,ProjectState" proof="manual">EXP-SCOPE-001 решения ссылаются на включённые работы согласованной редакции</invariant>
#   <invariant id="INV-CHOICE-001" requirement="REQ-CHOICE-001" checks="EXP-CHOICE-001" accepts="ClientChoice,DecisionCard,ProjectState" proof="manual">EXP-CHOICE-001 ответ и основание обязательны для выбора, рекомендация хранится отдельно</invariant>
#   <invariant id="INV-CODE-EVIDENCE-001" requirement="REQ-CODE-EVIDENCE-001" checks="EXP-CODE-EVIDENCE-001" accepts="CodeEvidence,ProjectState" proof="manual">EXP-CODE-EVIDENCE-001 ссылка на основание включает версию, файл, строки и статус проверки</invariant>
#   <invariant id="INV-HANDOFF-001" requirement="REQ-HANDOFF-001" checks="EXP-HANDOFF-001" accepts="ClientChoice,ProjectState" proof="manual">EXP-HANDOFF-001 основание выбора ссылается на материал этого проекта</invariant>
#   <invariant id="INV-ACCEPTANCE-001" requirement="REQ-ACCEPTANCE-001" checks="EXP-ACCEPTANCE-001" accepts="AcceptanceCheck,ProjectState" proof="manual">EXP-ACCEPTANCE-001 итог проверки требует полного сценария и фактического результата, номера уникальны</invariant>
#   <invariant id="INV-PAGES-001" requirement="REQ-PAGES-001" checks="EXP-PAGES-001" accepts="PageSnapshot,PageFragment,ProjectState" proof="manual">EXP-PAGES-001 непустые страницы привязаны к проверенной версии текста</invariant>
#   <invariant id="INV-TRACKER-001" requirement="REQ-TRACKER-001" checks="EXP-TRACKER-001" accepts="TrackerTask,ProjectState" proof="manual">EXP-TRACKER-001 номер уникален в проекте, задача связана с ролью в согласованной редакции</invariant>
#   <invariant id="INV-H34-REPORT-001" requirement="REQ-H34-001" checks="EXP-H34-001" accepts="ImportReport,SourceState" proof="manual">EXP-H34-001 источник хранит способ извлечения, количество страниц и предупреждения</invariant>
# </anchor7>
"""Validated JSON contracts for the local project workspace."""

from __future__ import annotations

import logging
import hashlib
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, field_validator, model_validator


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class ImportReport(BaseModel):
    method: str
    pages: int = 0
    extracted: int = 0
    warnings: list[str] = Field(default_factory=list)


class SourceState(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    id: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=80)
    kind: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(default="", max_length=2_000_000)
    recorded_at: str = Field(default_factory=utc_now, alias="recordedAt", max_length=64)
    occurred_at: str | None = Field(default=None, alias="occurredAt", max_length=64)
    file_id: str | None = Field(default=None, alias="fileId", max_length=80)
    extraction: ImportReport | None = None
    file_name: str | None = Field(default=None, alias="fileName", max_length=240)
    mime_type: str | None = Field(default=None, alias="mimeType", max_length=255)
    size: int | None = Field(default=None, ge=0)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @field_validator("occurred_at")
    @classmethod
    def validate_occurred_at(cls, value: str | None) -> str | None:
        if value:
            try:
                datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError as exc:
                logging.getLogger(__name__).debug("workspace.invalid_timestamp")
                raise ValueError("Дата и время должны быть в формате ISO 8601") from exc
        return value

    @field_validator("recorded_at")
    @classmethod
    def validate_recorded_at(cls, value: str) -> str:
        if value:
            try:
                datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError as exc:
                logging.getLogger(__name__).debug("workspace.invalid_timestamp")
                raise ValueError("Дата и время должны быть в формате ISO 8601") from exc
        return value


WeeklyHours = Annotated[float, Field(ge=0, le=120, allow_inf_nan=False)]


class Chapter(BaseModel):
    """Глава руководства: адресат задаётся ролью, состав собирается вручную."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    name: str = Field(default="", max_length=200)
    role: str = Field(default="", max_length=120)
    text: str = Field(default="", max_length=2_000_000)
    screen: str = Field(default="", max_length=200)
    shot: str = Field(default="", max_length=200)
    pending: bool = False


class ScopeDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=2_000_000)
    rows: list[Annotated[int, Field(ge=0, lt=5000)]] = Field(max_length=5000)
    status: Literal["pending", "matched", "changed", "outside"]
    reason: str = Field(default="", max_length=4000)


class ClientChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected: int = Field(ge=0)
    answer: str = Field(min_length=1, pattern=r"\S")
    basis: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    sourceId: str = Field(default="", max_length=80)
    impact: str = Field(default="", max_length=4000)
    recorded: str = Field(min_length=1, max_length=64)
    clause: str = Field(default="", pattern=r"^(N?FR-[0-9]+)?$")
    wording: str = ""
    version: int = Field(default=0, ge=0)
    row: int = Field(default=-1, ge=-1)


class DecisionCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: int = Field(ge=0)
    options: list[Annotated[str, Field(max_length=500, pattern=r"\S")]] = Field(min_length=2, max_length=26)
    recommended: int | None = Field(default=None, ge=0)
    history: list[ClientChoice] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def check_options(self) -> DecisionCard:
        if len({s.strip().casefold() for s in self.options}) != len(self.options):
            raise ValueError("Варианты должны различаться")
        if self.recommended is not None and self.recommended >= len(self.options):
            raise ValueError("Неизвестная рекомендация")
        if any(item.selected >= len(self.options) for item in self.history):
            raise ValueError("Неизвестный вариант решения")
        return self


class CodeEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str = Field(min_length=1, max_length=80)
    claim: str = Field(pattern=r"\S", max_length=300)
    repo: str = Field(pattern=r"\S", max_length=2000)
    wording: str = Field(default="", max_length=2_000_000)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    excerpt: str = Field(min_length=1, max_length=20000)
    stand: str = Field(default="", max_length=2000)
    build: str = Field(default="", max_length=200)
    observation: str = Field(default="", max_length=4000)
    requirement: str = Field(default="", pattern=r"^(N?FR-[0-9]+)?$")
    ref: str = Field(min_length=1, max_length=200)
    path: str = Field(min_length=1, max_length=1000, pattern=r"^[^\\\n\r]+$")
    start: int = Field(ge=1, le=2_000_000)
    end: int = Field(ge=1, le=2_000_000)
    finding: Literal["supports", "not_found", "not_checked"]
    note: str = Field(pattern=r"\S", max_length=4000)

    @model_validator(mode="after")
    def check_range(self) -> CodeEvidence:
        if self.end < self.start or self.end - self.start != self.excerpt.count("\n"):
            raise ValueError("Конец диапазона должен быть не раньше начала")
        if not self.path.strip() or not self.ref.strip() or self.ref.strip().lower() in ("head", "main", "master"):
            raise ValueError("Укажите неизменяемую ссылку на версию")
        if self.observation and (not self.stand.strip() or self.build != self.ref):
            raise ValueError("Для наблюдения нужны стенд и совпадающая версия")
        if hashlib.sha256(self.excerpt.encode("utf-8")).hexdigest() != self.digest:
            raise ValueError("Контрольная сумма фрагмента не совпадает")
        return self


class AcceptanceCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(pattern=r"^N?FR-[0-9]+:[1-9][0-9]*$", max_length=100)
    wording: str = Field(pattern=r"\S", max_length=2_000_000)
    criterion: str = Field(pattern=r"\S", max_length=2_000_000)
    given: str = Field(max_length=4000)
    action: str = Field(max_length=4000)
    expected: str = Field(max_length=20000)
    status: Literal["ready", "clarify", "blocked", "passed", "failed"]
    evidence: str = Field(max_length=4000)

    @model_validator(mode="after")
    def check_result(self) -> AcceptanceCheck:
        if self.status in ("ready", "passed", "failed") and not all(
            field.strip() for field in (self.given, self.action, self.expected)
        ):
            raise ValueError("Укажите условия, действие и ожидаемый результат")
        if self.status != "ready" and not self.evidence.strip():
            raise ValueError("Укажите наблюдение или причину пропуска")
        return self


class PageFragment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=2000, pattern=r"^https?://\S+$")
    start: int = Field(ge=1)
    end: int = Field(ge=1)

    @field_validator("url")
    @classmethod
    def validate_address(cls, value: str) -> str:
        TypeAdapter(HttpUrl).validate_python(value)
        return value  # Сохраняем исходное написание пути и параметров.


class PageSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["Клиент", "Конкурент"]
    path: str = Field(pattern=r"\S", max_length=1000)
    captured: str = Field(max_length=64)
    text: str = Field(max_length=2_000_000)
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    pages: list[PageFragment] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_snapshot(self) -> PageSnapshot:
        if datetime.fromisoformat(self.captured).tzinfo is None:
            raise ValueError("Укажите время получения с часовым поясом")
        if hashlib.sha256(self.text.encode()).hexdigest() != self.digest:
            raise ValueError("Контрольная сумма снимка не совпадает")
        lines = self.text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        for page in self.pages:
            if page.end > len(lines) or not any(
                line.strip() and not line.strip().lower().startswith(("url:", "## ", "---"))
                for line in lines[page.start - 1:page.end]
            ):
                raise ValueError("Пустой фрагмент или неверный диапазон строк")
        if len({page.url for page in self.pages}) != len(self.pages):
            raise ValueError("Повтор адреса в снимке")
        return self


class TrackerTask(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    number: str = Field(min_length=1, max_length=80)
    version: int = Field(ge=1)
    row: int = Field(ge=0)
    role: Literal["design", "dev"]
    scope: str = Field(max_length=4000)
    decision: str = Field(max_length=2000)
    acceptance: str = Field(max_length=4000)
    actual: float | None = Field(ge=0, le=1_000_000, multiple_of=0.01)
    remaining: float | None = Field(ge=0, le=1_000_000, multiple_of=0.01)


class ProjectState(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    id: str = Field(default="", min_length=0, max_length=80)
    revision: int = Field(default=0, ge=0)
    created_at: str = Field(default="", alias="createdAt", max_length=64)
    updated_at: str = Field(default="", alias="updatedAt", max_length=64)
    name: str = Field(min_length=1, max_length=160)
    site: str = Field(default="", max_length=2000)
    visual: str = Field(default="", max_length=20_000)
    logic: str = Field(default="", max_length=20_000)
    sources: list[SourceState] = Field(default_factory=list, max_length=500)
    snapshots: list[PageSnapshot] = Field(default_factory=list, max_length=500)
    questions: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)
    decisions: list[DecisionCard] = Field(default_factory=list, max_length=2000)
    code_evidence: list[CodeEvidence] = Field(default_factory=list, alias="codeEvidence", max_length=5000)
    req: list[str] = Field(default_factory=list, max_length=2000)
    approved: list[int] = Field(default_factory=list, max_length=100)
    reports: dict[str, str] = Field(default_factory=dict)
    review: str = Field(default="", max_length=2_000_000)
    spec: str = Field(default="", max_length=2_000_000)
    appendix: str = Field(default="", max_length=2_000_000)
    checks: list[AcceptanceCheck] = Field(default_factory=list, max_length=5000)
    scope_version: int = Field(default=0, alias="scopeVersion", ge=0, le=2000)
    scope_reviews: dict[Annotated[str, Field(pattern=r"^[1-9][0-9]{0,3}$")], dict[str, ScopeDecision]] = Field(
        default_factory=dict, alias="scopeReviews", max_length=2000
    )
    stale: bool = False
    rows: list[dict[str, Any]] = Field(default_factory=list, max_length=5000)
    rate: float = Field(default=1500, ge=0, le=100_000_000)
    versions: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)
    tasks: list[TrackerTask] = Field(default_factory=list, max_length=5000)
    offer_settings: dict[str, str | float | list[WeeklyHours | None]] = Field(
        default_factory=dict, alias="offerSettings"
    )
    chapters: list[Chapter] = Field(default_factory=list, max_length=2000)
    mode: str = Field(default="Код", max_length=80)
    repo: str = Field(default="", max_length=2000)
    base: str = Field(default="", max_length=200)
    head: str = Field(default="", max_length=200)
    stand: str = Field(default="", max_length=2000)
    build: str = Field(default="", max_length=200)
    history: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)
    changes: list[str] = Field(default_factory=list, max_length=2000)
    log: list[str] = Field(default_factory=list, max_length=5000)

    @model_validator(mode="after")
    def validate_tasks(self) -> ProjectState:
        numbers = set()
        for task in self.tasks:
            key = task.number.casefold()
            if key in numbers:
                raise ValueError("Номер задачи уже используется в проекте")
            numbers.add(key)
            offer = self.versions[task.version - 1] if task.version <= len(self.versions) else {}
            rows = offer.get("rows")
            if not offer.get("approvedAt") or not isinstance(rows, list) or task.row >= len(rows):
                raise ValueError("Выберите строку согласованной сметы")
            row = rows[task.row]
            if not isinstance(row, dict) or row.get("included") is False:
                raise ValueError("Работа отсутствует в смете")
            answers = row.get("answers")
            answer = answers.get(task.role) if isinstance(answers, dict) else None
            hours = row.get(task.role)
            if isinstance(answer, dict) and answer.get("decision") == "accept":
                hours = answer.get("hours")
            elif task.role == "dev" and row.get("reply") is not None:
                hours = row["reply"]
            if type(hours) not in (int, float) or not hours > 0:
                raise ValueError("Для роли нет плановых часов")
        return self

    @model_validator(mode="after")
    def validate_checks(self) -> ProjectState:
        if len({check.key for check in self.checks}) != len(self.checks):
            raise ValueError("Повтор номера критерия")
        return self

    @model_validator(mode="after")
    def validate_decisions(self) -> ProjectState:
        source_ids = {source.id for source in self.sources}
        if len(source_ids) != len(self.sources):
            raise ValueError("Идентификаторы материалов должны быть уникальны")
        for card in self.decisions:
            if card.question >= len(self.questions):
                raise ValueError("Вопрос отсутствует в проекте")
            for item in card.history:
                if item.sourceId and item.sourceId not in source_ids:
                    raise ValueError("Материал решения отсутствует в проекте")
                if not item.version and item.row == -1:
                    continue
                if not 1 <= item.version <= len(self.versions):
                    raise ValueError("Неизвестная редакция сметы")
                offer = self.versions[item.version - 1]
                rows = offer.get("rows", [])
                if not offer.get("approvedAt") or not 0 <= item.row < len(rows) or rows[item.row].get("included") is False:
                    raise ValueError("Выберите работу из согласованной сметы")
        return self

    @model_validator(mode="after")
    def validate_scope(self) -> ProjectState:
        versions = set(self.scope_reviews)
        if self.scope_version:
            versions.add(str(self.scope_version))
        for key in versions:
            index = int(key) - 1
            if index >= len(self.versions) or not self.versions[index].get("approvedAt"):
                raise ValueError("Для сверки выберите согласованную редакцию")
            rows = self.versions[index].get("rows", [])
            for decision in self.scope_reviews.get(key, {}).values():
                if any(n >= len(rows) or rows[n].get("included") is False for n in decision.rows):
                    raise ValueError("Работа не входит в выбранную редакцию")
                if decision.status in ("matched", "changed") and not decision.rows:
                    raise ValueError("Выберите связанную работу")
                if decision.status == "outside" and decision.rows:
                    raise ValueError("Для пункта вне сметы снимите связи с работами")
        return self

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Название проекта не может быть пустым")
        return value


class ProjectSummary(BaseModel):
    """Краткое описание проекта для списков без полного состояния."""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(max_length=80)
    name: str = Field(min_length=1, max_length=160)
    revision: int = Field(ge=0)
    questions: int = Field(ge=0)
    sources: int = Field(ge=0)
    updated_at: str = Field(default="", alias="updatedAt", max_length=64)


class SaveProjectRequest(BaseModel):
    expected_revision: int = Field(ge=1)
    state: ProjectState


class CreateSourceRequest(BaseModel):
    kind: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(default="", max_length=2_000_000)
    occurred_at: str | None = Field(default=None, alias="occurredAt", max_length=64)

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    @field_validator("occurred_at")
    @classmethod
    def validate_occurred_at(cls, value: str | None) -> str | None:
        if value:
            try:
                datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError as exc:
                logging.getLogger(__name__).debug("workspace.invalid_timestamp")
                raise ValueError("Дата и время должны быть в формате ISO 8601") from exc
        return value


class RestoreRevisionRequest(BaseModel):
    expected_revision: int = Field(ge=1)


class ModelRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=64_000, pattern=r"\S")
    task: str = Field(default="Подготовь черновик главы руководства по переданному материалу. Отметь недостающие сведения.",
                      min_length=1, max_length=4000, pattern=r"\S")
    task_id: str | None = Field(default=None, max_length=120)


class ModelAttemptStart(BaseModel):
    @model_validator(mode="after")
    def log_validation(self) -> ModelAttemptStart:
        logging.getLogger(__name__).debug("model.attempt_validated")
        return self

    provider: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=120)
    prompt_version: str = Field(min_length=1, max_length=120)
    task_id: str | None = Field(default=None, max_length=120)


class ModelAttemptFinish(BaseModel):
    status: str = Field(pattern=r"^(success|failed|cancelled)$")
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    cost_amount: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=12)
    cost_complete: bool = False
    error_code: str | None = Field(default=None, max_length=100)


class ModelAttemptStarted(BaseModel):
    attempt_id: str


class ModelAttempt(BaseModel):
    """Сохранённая попытка обращения к модели для ответов API."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    project_id: str
    task_id: str | None = None
    provider: str
    model: str
    prompt_version: str
    status: str
    started_at: str
    finished_at: str | None = None
    duration_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_amount: float | None = None
    currency: str | None = None
    cost_complete: bool = False
    error_code: str | None = None


class RevisionInfo(BaseModel):
    revision: int = Field(ge=1)
    created_at: str = Field(alias="createdAt")


class GuideReleaseFile(BaseModel):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(ge=0)


class GuideRelease(BaseModel):
    id: str
    project_id: str
    revision: int = Field(ge=1)
    created_at: str
    chapters: int = Field(ge=0)
    files: dict[str, GuideReleaseFile]
    notes: list[str] = Field(default_factory=list)


class ModelRunUsage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_amount: float | None = None
    currency: str | None = None


class ModelRunResult(BaseModel):
    text: str
    usage: ModelRunUsage
    provider: str
    model: str
    prompt_version: str
    finish_reason: str | None = None

