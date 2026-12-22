# <anchor7 module="pm_toolkit.model_attempts" layer="application" domain="model-usage" classifiers="LAYER-APPLICATION, DOMAIN-MODEL-USAGE" summary="Ведёт журнал попыток модели: запись до вызова, однократное завершение и чтение истории.">
#   <invariant id="INV-MODEL-ATTEMPT-001" requirement="REQ-MODEL-LOG-001" checks="EXP-MODEL-LOG-001,EXP-ATTEMPT-001" accepts="start,finish,history,find,AttemptNotFound" proof="log" logs="model.attempt_started">EXP-MODEL-LOG-001 попытка фиксируется до выполнения операции и хранит исход, длительность и полноту тарифа</invariant>
# </anchor7>
"""SQL and validation for the append-once model attempt ledger."""

from __future__ import annotations

import logging
import math
import sqlite3
from datetime import datetime
from typing import Any
from uuid import uuid4

from .schemas import utc_now

ATTEMPT_COLUMNS = (
    "id, project_id, task_id, provider, model, prompt_version, status, started_at, finished_at, "
    "duration_ms, input_tokens, output_tokens, "
    "CASE WHEN cost_micros IS NULL THEN NULL ELSE cost_micros / 1000000.0 END AS cost_amount, "
    "currency, cost_complete, error_code"
)


class AttemptNotFound(Exception):
    """The requested model attempt is not in the local registry."""


def start(
    connection: sqlite3.Connection,
    project_id: str,
    provider: str,
    model: str,
    prompt_version: str,
    task_id: str | None = None,
) -> str:
    attempt_id = uuid4().hex
    connection.execute(
        """INSERT INTO model_attempts
           (id, project_id, task_id, provider, model, prompt_version, status, started_at)
           VALUES (?, ?, ?, ?, ?, ?, 'started', ?)""",
        (attempt_id, project_id, task_id, provider, model, prompt_version, utc_now()),
    )
    logging.getLogger(__name__).info("model.attempt_started", extra={"attempt_id": attempt_id})
    return attempt_id


def finish(
    connection: sqlite3.Connection,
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
    if status not in {"success", "failed", "cancelled"}:
        raise ValueError("Недопустимый результат попытки")
    for token_count in (input_tokens, output_tokens):
        if token_count is not None and token_count < 0:
            raise ValueError("Количество токенов не может быть отрицательным")
    if cost_amount is not None and (not math.isfinite(cost_amount) or cost_amount < 0):
        raise ValueError("Стоимость не может быть отрицательной")
    if cost_complete and (cost_amount is None or not currency):
        raise ValueError("Полная стоимость требует суммы и валюты")
    cost_micros = None if cost_amount is None else round(cost_amount * 1_000_000)
    finished_at = utc_now()
    attempt = connection.execute(
        "SELECT started_at FROM model_attempts WHERE id = ? AND status = 'started'",
        (attempt_id,),
    ).fetchone()
    if attempt is None:
        raise ValueError("Попытка не найдена или уже завершена")
    start_time = datetime.fromisoformat(attempt["started_at"])
    finish_time = datetime.fromisoformat(finished_at)
    duration_ms = max(0, int((finish_time - start_time).total_seconds() * 1000))
    cursor = connection.execute(
        """UPDATE model_attempts SET status = ?, finished_at = ?, duration_ms = ?, input_tokens = ?,
           output_tokens = ?, cost_micros = ?, currency = ?, cost_complete = ?, error_code = ?
           WHERE id = ? AND status = 'started'""",
        (
            status,
            finished_at,
            duration_ms,
            input_tokens,
            output_tokens,
            cost_micros,
            currency,
            int(cost_complete),
            (error_code or "")[:100] or None,
            attempt_id,
        ),
    )
    if cursor.rowcount != 1:
        raise ValueError("Попытка не найдена или уже завершена")
    row = connection.execute(
        f"SELECT {ATTEMPT_COLUMNS} FROM model_attempts WHERE id = ?", (attempt_id,)
    ).fetchone()
    return dict(row)


def history(connection: sqlite3.Connection, project_id: str) -> list[dict[str, Any]]:
    rows = connection.execute(
        f"SELECT {ATTEMPT_COLUMNS} FROM model_attempts WHERE project_id = ? ORDER BY started_at DESC, id DESC",
        (project_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def find(connection: sqlite3.Connection, attempt_id: str) -> dict[str, Any]:
    row = connection.execute(
        f"SELECT {ATTEMPT_COLUMNS} FROM model_attempts WHERE id = ?", (attempt_id,)
    ).fetchone()
    if row is None:
        raise AttemptNotFound(attempt_id)
    return dict(row)
