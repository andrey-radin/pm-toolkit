# <anchor7 module="pm_toolkit.model_ledger" layer="application" domain="model-usage" classifiers="LAYER-APPLICATION, DOMAIN-MODEL-USAGE" summary="Записывает попытку и версию задания до вызова исполнителя и сохраняет каждый успешный или неуспешный исход.">
#   <invariant id="INV-MODEL-LEDGER-001" requirement="REQ-MODEL-LOG-001" checks="EXP-MODEL-LOG-001,EXP-CALL-001" accepts="tracked_model_call,ModelUsage" proof="log" logs="model.call">EXP-MODEL-LOG-001 подменный исполнитель видит начатую попытку до собственного вызова, а завершение оставляет измеримую запись</invariant>
# </anchor7>
"""Call wrapper that writes an attempt before invoking a model provider."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Awaitable, Callable, TypeVar

from .store import WorkspaceStore

T = TypeVar("T")


@dataclass(frozen=True)
class ModelUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_amount: float | None = None
    currency: str | None = None


async def tracked_model_call(
    store: WorkspaceStore,
    *,
    project_id: str,
    provider: str,
    model: str,
    prompt_version: str,
    call: Callable[[], Awaitable[T]],
    usage_of: Callable[[T], ModelUsage] | None = None,
    task_id: str | None = None,
) -> T:
    """Persist the attempt first, then run and record the provider operation."""
    attempt_id = store.start_model_attempt(
        project_id=project_id,
        provider=provider,
        model=model,
        prompt_version=prompt_version,
        task_id=task_id,
    )
    try:
        logging.getLogger(__name__).info("model.call", extra={"attempt_id": attempt_id})
        result = await call()
    except BaseException as exc:
        store.finish_model_attempt(
            attempt_id,
            status="cancelled" if exc.__class__.__name__ == "CancelledError" else "failed",
            error_code=type(exc).__name__,
        )
        raise

    try:
        usage = usage_of(result) if usage_of else ModelUsage()
    except Exception as exc:
        store.finish_model_attempt(
            attempt_id,
            status="success",
            error_code=f"usage:{type(exc).__name__}",
        )
        return result
    store.finish_model_attempt(
        attempt_id,
        status="success",
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cost_amount=usage.cost_amount,
        currency=usage.currency,
        cost_complete=usage.cost_amount is not None and bool(usage.currency),
    )
    return result
