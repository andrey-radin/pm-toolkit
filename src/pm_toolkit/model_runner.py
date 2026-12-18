# <anchor7 module="pm_toolkit.model_runner" layer="application" domain="model-usage" classifiers="LAYER-APPLICATION, DOMAIN-MODEL-USAGE" summary="Исполняет серверные задания моделей через ограниченный HTTP и журналирует каждую попытку.">
#   <invariant id="INV-CLOSEOUT-MODELS-001" requirement="REQ-CLOSEOUT-001" checks="EXP-CLOSEOUT-001" accepts="ModelConfig,ModelResult,ModelRunnerError,ModelConfigurationError,ModelBudgetError,ModelResponseError,ModelTimeoutError,ModelHTTPError,configuration_status,run_model" proof="manual">EXP-CLOSEOUT-001 HTTP начинается после записи попытки; ключи и адрес доступны только серверу, неизвестная стоимость остаётся неполной</invariant>
# </anchor7>
"""Server-only chat completions runner; no network calls happen at import time.

PM_MODEL_* variables configure the server, never a browser request. ENDPOINT is
the full chat completions URL. BUDGET_AMOUNT authorizes a per-run expenditure in
CURRENCY. With configured flat tariffs a conservative byte-based estimate is
checked before dispatch, including retries. This is not a provider billing cap;
unknown usage/tariffs remain unknown. Use the provider's own spending controls
for a hard account limit. Retries default to zero because failures may be billed.
"""

from __future__ import annotations

import asyncio
import hashlib
import http.client
import json
import math
import os
import socket
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit

from .model_ledger import ModelUsage, tracked_model_call
from .store import WorkspaceStore

PROMPT_PATH = Path(__file__).with_name("prompts") / "model_task_v1.txt"


class ModelRunnerError(RuntimeError):
    """Safe public failure without provider bodies, URLs or credentials."""


class ModelConfigurationError(ModelRunnerError):
    pass


class ModelBudgetError(ModelRunnerError):
    pass


class ModelResponseError(ModelRunnerError):
    pass


class ModelTimeoutError(ModelRunnerError):
    pass


class ModelHTTPError(ModelRunnerError):
    def __init__(self, status: int) -> None:
        self.status = status
        super().__init__(f"Сервис модели вернул HTTP {status}")


@dataclass(frozen=True)
class ModelConfig:
    """Trusted server settings. Do not construct from a request body."""

    provider: str = ""
    endpoint: str = field(default="", repr=False)
    model: str = ""
    api_key: str = field(default="", repr=False)
    budget_amount: float | None = None
    currency: str = "USD"
    input_per_million: float | None = None
    output_per_million: float | None = None
    timeout_seconds: float = 30
    max_output_tokens: int = 2048
    max_input_bytes: int = 64_000
    max_response_bytes: int = 256_000
    retries: int = 0
    token_parameter: str = "max_completion_tokens"

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> ModelConfig:
        env = os.environ if environ is None else environ

        def number(name: str, default: str | None = None, kind: type = float):
            value = env.get(f"PM_MODEL_{name}", default)
            return None if value is None or value == "" else kind(value)

        try:
            return cls(
                provider=env.get("PM_MODEL_PROVIDER", "").strip(),
                endpoint=env.get("PM_MODEL_ENDPOINT", "").strip(),
                model=env.get("PM_MODEL_NAME", "").strip(),
                api_key=env.get("PM_MODEL_API_KEY", ""),
                budget_amount=number("BUDGET_AMOUNT"),
                currency=env.get("PM_MODEL_CURRENCY", "USD"),
                input_per_million=number("INPUT_PER_MILLION"),
                output_per_million=number("OUTPUT_PER_MILLION"),
                timeout_seconds=number("TIMEOUT_SECONDS", "30"),
                max_output_tokens=number("MAX_OUTPUT_TOKENS", "2048", int),
                max_input_bytes=number("MAX_INPUT_BYTES", "64000", int),
                max_response_bytes=number("MAX_RESPONSE_BYTES", "256000", int),
                retries=number("RETRIES", "0", int),
                token_parameter=env.get("PM_MODEL_TOKEN_PARAMETER", "max_completion_tokens"),
            )
        except (ValueError, TypeError):
            raise ModelConfigurationError("Некорректные числовые настройки модели") from None

    def validate(self) -> None:
        if not all((self.provider.strip(), self.endpoint.strip(), self.model.strip(), self.api_key.strip())):
            raise ModelConfigurationError("Модель не настроена: задайте provider, endpoint, model и API key на сервере")
        if len(self.provider) > 120 or len(self.model) > 120:
            raise ModelConfigurationError("Слишком длинное имя провайдера или модели")
        if any(ord(c) < 32 or ord(c) > 126 for c in self.api_key):
            raise ModelConfigurationError("Некорректный API key")
        try:
            url = urlsplit(self.endpoint)
            port = url.port
        except ValueError:
            raise ModelConfigurationError("Некорректный endpoint модели") from None
        if (url.scheme not in {"https", "http"} or not url.hostname or url.username
                or url.password or url.query or url.fragment or not url.path
                or any(ord(c) < 33 for c in self.endpoint) or port == 0):
            raise ModelConfigurationError("Требуется полный HTTP(S) endpoint без credentials/query/fragment")
        if url.scheme == "http" and url.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ModelConfigurationError("Для внешнего сервиса модели требуется HTTPS")
        for value in (self.timeout_seconds, self.budget_amount):
            if value is None or not math.isfinite(value) or value <= 0:
                raise ModelConfigurationError("Задайте положительные timeout и бюджет вызова на сервере")
        for value in (self.input_per_million, self.output_per_million):
            if value is not None and (not math.isfinite(value) or value < 0):
                raise ModelConfigurationError("Тариф должен быть конечным неотрицательным числом")
        if not self.currency.strip() or len(self.currency) > 12:
            raise ModelConfigurationError("Укажите валюту бюджета и тарифов")
        if (any(type(v) is not int or v <= 0 for v in (
                self.max_output_tokens, self.max_input_bytes, self.max_response_bytes))
                or type(self.retries) is not int or not 0 <= self.retries <= 2
                or self.timeout_seconds > 300):
            raise ModelConfigurationError("Недопустимые лимиты модели")
        if self.token_parameter not in {"max_tokens", "max_completion_tokens"}:
            raise ModelConfigurationError("Неизвестный параметр лимита токенов")


def configuration_status(config: ModelConfig | None = None) -> dict[str, object]:
    """Safe for API output; deliberately omit endpoint and key."""
    try:
        settings = config if config is not None else ModelConfig.from_env()
        settings.validate()
        prompt = PROMPT_PATH.read_text(encoding="utf-8")
        if not prompt.strip():
            raise ModelConfigurationError("Файл задания модели пуст")
    except (ModelConfigurationError, OSError) as exc:
        reason = str(exc) if isinstance(exc, ModelConfigurationError) else "Файл задания модели недоступен"
        return {"configured": False, "reason": reason}
    return {
        "configured": True, "provider": settings.provider, "model": settings.model,
        "timeout_seconds": settings.timeout_seconds,
        "max_output_tokens": settings.max_output_tokens, "retries": settings.retries,
        "budget_amount": settings.budget_amount, "currency": settings.currency,
        "pricing_configured": settings.input_per_million is not None and settings.output_per_million is not None,
        "budget_scope": "per_run_estimate",
    }


@dataclass(frozen=True)
class ModelResult:
    text: str
    usage: ModelUsage
    provider: str
    model: str
    prompt_version: str
    finish_reason: str


def _usage(payload: dict, config: ModelConfig) -> ModelUsage:
    usage = payload.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    incoming = usage.get("prompt_tokens")
    outgoing = usage.get("completion_tokens")
    incoming = incoming if type(incoming) is int and incoming >= 0 else None
    outgoing = outgoing if type(outgoing) is int and outgoing >= 0 else None
    cost = None
    if (incoming is not None and outgoing is not None
            and config.input_per_million is not None and config.output_per_million is not None):
        amount = (incoming * config.input_per_million + outgoing * config.output_per_million) / 1_000_000
        cost = amount if math.isfinite(amount) else None
    return ModelUsage(incoming, outgoing, cost, config.currency if cost is not None else None)


def _request(config: ModelConfig, body: bytes, prompt_version: str) -> ModelResult:
    url = urlsplit(config.endpoint)
    connection_type = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    connection = connection_type(url.hostname, url.port, timeout=config.timeout_seconds)
    deadline = time.monotonic() + config.timeout_seconds
    try:
        connection.request("POST", url.path, body=body, headers={
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json", "Accept": "application/json",
        })
        response = connection.getresponse()
        if response.status != 200:
            # Never follow redirects or expose provider error bodies.
            raise ModelHTTPError(response.status)
        content = bytearray()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ModelTimeoutError("Истекло время ответа модели")
            if connection.sock is not None:
                connection.sock.settimeout(remaining)
            chunk = response.read1(min(8192, config.max_response_bytes + 1 - len(content)))
            if not chunk:
                break
            content.extend(chunk)
            if len(content) > config.max_response_bytes:
                raise ModelResponseError("Ответ модели превысил лимит размера")
        try:
            payload = json.loads(content)
            choice = payload["choices"][0]
            text = choice["message"]["content"]
            finish = choice["finish_reason"]
            if not isinstance(text, str) or not text.strip() or finish != "stop":
                raise ValueError
            usage = _usage(payload, config)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ModelResponseError("Модель вернула неполный или неподдерживаемый ответ") from None
        return ModelResult(text, usage, config.provider, config.model, prompt_version, finish)
    except (TimeoutError, socket.timeout):
        raise ModelTimeoutError("Истекло время ответа модели") from None
    except (OSError, http.client.HTTPException):
        raise ModelRunnerError("Не удалось связаться с сервисом модели") from None
    finally:
        connection.close()


async def run_model(
    store: WorkspaceStore,
    project_id: str,
    *,
    task: str,
    text: str,
    task_id: str | None = None,
    config: ModelConfig | None = None,
) -> ModelResult:
    """Run a textual task using trusted server config, recording every dispatch.

    Cancellation marks the ledger cancelled. The bounded HTTP worker may still
    finish at the provider; cancellation does not guarantee that billing stops.
    The caller decides where to persist the returned text in project state.
    """
    settings = config if config is not None else ModelConfig.from_env()
    settings.validate()
    if not task.strip() or not text.strip() or len(task.encode("utf-8")) > 8000:
        raise ValueError("Укажите непустые задание и текст; задание — до 8000 байт")
    if task_id is not None and len(task_id) > 120:
        raise ValueError("Слишком длинный идентификатор задания")
    try:
        prompt = PROMPT_PATH.read_text(encoding="utf-8")
    except OSError:
        raise ModelConfigurationError("Файл задания модели недоступен") from None
    if not prompt.strip():
        raise ModelConfigurationError("Файл задания модели пуст")
    prompt_version = "model-task-v1:" + hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    user_text = json.dumps({"task": task, "text": text}, ensure_ascii=False)
    input_bytes = len(prompt.encode("utf-8")) + len(user_text.encode("utf-8"))
    if input_bytes > settings.max_input_bytes:
        raise ValueError("Материал превышает лимит входного текста модели")
    if settings.input_per_million is not None and settings.output_per_million is not None:
        estimated = ((input_bytes + 256) * settings.input_per_million
                     + settings.max_output_tokens * settings.output_per_million) / 1_000_000
        if estimated * (settings.retries + 1) > settings.budget_amount:
            raise ModelBudgetError("Оценка стоимости с учётом повторов превышает бюджет вызова")
    body = json.dumps({
        "model": settings.model,
        "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": user_text}],
        settings.token_parameter: settings.max_output_tokens,
        "stream": False,
    }, ensure_ascii=False).encode("utf-8")

    async def call() -> ModelResult:
        try:
            async with asyncio.timeout(settings.timeout_seconds):
                return await asyncio.to_thread(_request, settings, body, prompt_version)
        except TimeoutError:
            raise ModelTimeoutError("Истекло время ответа модели") from None

    for attempt in range(settings.retries + 1):
        try:
            return await tracked_model_call(
                store, project_id=project_id, task_id=task_id,
                provider=settings.provider, model=settings.model, prompt_version=prompt_version,
                call=call, usage_of=lambda result: result.usage,
            )
        except ModelHTTPError as exc:
            if attempt == settings.retries or exc.status not in {429, 500, 502, 503, 504}:
                raise
            await asyncio.sleep(0.25 * (attempt + 1))
    raise AssertionError("Недостижимая ветка исполнения")
