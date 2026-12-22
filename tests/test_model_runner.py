"""Реальный локальный HTTP проверяет контракт, журнал и отказные сценарии."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pm_toolkit.model_attempts import ATTEMPT_COLUMNS
from pm_toolkit.model_runner import (
    ModelBudgetError, ModelConfig, ModelConfigurationError, ModelHTTPError,
    ModelResponseError, ModelTimeoutError, configuration_status, run_model,
)
from pm_toolkit.store import ProjectNotFound, WorkspaceStore


class ModelRunnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.store = WorkspaceStore(root / "workspace.sqlite3", root / "files")
        self.project_id = self.store.create_project({"name": "Проверка модели"})["id"]
        self.requests = []
        self.visible_attempts = []
        self.statuses = [200]
        self.delay = 0
        self.response = {
            "choices": [{"message": {"content": "Проверенный результат"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 25},
        }
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                owner.requests.append((self.path, dict(self.headers), json.loads(body)))
                owner.visible_attempts.append(owner.attempts())
                time.sleep(owner.delay)
                status = owner.statuses.pop(0) if len(owner.statuses) > 1 else owner.statuses[0]
                content = owner.response if isinstance(owner.response, bytes) else json.dumps(owner.response).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Length", str(len(content)))
                    self.send_header("Location", "http://127.0.0.1:1/do-not-follow")
                    self.end_headers()
                    self.wfile.write(content)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.config = ModelConfig(
            provider="local-test", endpoint=f"http://127.0.0.1:{self.server.server_port}/v1/chat/completions",
            model="explicit-test-model", api_key="server-secret", budget_amount=1,
            input_per_million=1, output_per_million=2,
        )

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def attempts(self):
        with closing(sqlite3.connect(self.store.database_path)) as connection:
            connection.row_factory = sqlite3.Row
            return [
                dict(row)
                for row in connection.execute(
                    f"SELECT {ATTEMPT_COLUMNS} FROM model_attempts ORDER BY rowid"
                )
            ]

    async def run_task(self, **changes):
        return await run_model(self.store, self.project_id, task="Выдели вопросы", text="Материал клиента",
                               task_id="analysis-1", config=replace(self.config, **changes))

    async def test_http_contract_ledger_before_dispatch_and_cost(self):
        result = await self.run_task()
        self.assertEqual(result.text, "Проверенный результат")
        path, headers, body = self.requests[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer server-secret")
        self.assertEqual(body["model"], "explicit-test-model")
        self.assertEqual(body["max_completion_tokens"], 2048)
        self.assertFalse(body["stream"])
        self.assertEqual(json.loads(body["messages"][1]["content"])["text"], "Материал клиента")
        self.assertEqual(self.visible_attempts[0][0]["status"], "started")
        attempt = self.attempts()[0]
        self.assertEqual(attempt["status"], "success")
        self.assertEqual(attempt["task_id"], "analysis-1")
        self.assertEqual(attempt["prompt_version"], result.prompt_version)
        self.assertAlmostEqual(attempt["cost_amount"], 0.00015)
        self.assertEqual(attempt["cost_complete"], 1)
        self.assertEqual(attempt["currency"], "USD")
        self.assertIsNotNone(attempt["duration_ms"])

    async def test_retry_has_distinct_precommitted_attempt(self):
        self.statuses = [503, 200]
        await self.run_task(retries=1)
        attempts = self.attempts()
        self.assertEqual([row["status"] for row in attempts], ["failed", "success"])
        self.assertNotEqual(attempts[0]["id"], attempts[1]["id"])
        self.assertEqual([row["status"] for row in self.visible_attempts[1]], ["failed", "started"])
        self.assertIsNone(attempts[0]["cost_amount"])

    async def test_unknown_pricing_and_missing_or_invalid_usage_stay_incomplete(self):
        await self.run_task(input_per_million=None)
        for usage in (None, {"prompt_tokens": True, "completion_tokens": -1}, {"prompt_tokens": 100}):
            self.response["usage"] = usage
            await self.run_task()
        for row in self.attempts():
            self.assertIsNone(row["cost_amount"])
            self.assertEqual(row["cost_complete"], 0)

    async def test_failed_http_does_not_expose_secrets_or_retry_auth_or_redirects(self):
        self.response = b"server-secret confidential-provider-body"
        for status in (401, 302):
            self.statuses = [status]
            with self.assertRaises(ModelHTTPError) as caught:
                await self.run_task(retries=2)
            self.assertNotIn("secret", str(caught.exception))
        self.assertEqual(len(self.requests), 2)
        self.assertTrue(all(row["status"] == "failed" for row in self.attempts()))

    async def test_malformed_oversized_and_truncated_responses_fail(self):
        for response in (b"bad-json", b"x" * 1000, {"choices": []},
                         {"choices": [{"message": {"content": "обрезано"}, "finish_reason": "length"}]}):
            self.response = response
            with self.assertRaises(ModelResponseError):
                await self.run_task(max_response_bytes=500)
        self.assertTrue(all(row["status"] == "failed" for row in self.attempts()))

    async def test_timeout_is_recorded_without_automatic_retry(self):
        self.delay = 0.15
        with self.assertRaises(ModelTimeoutError):
            await self.run_task(timeout_seconds=0.03, retries=2)
        self.assertEqual(self.attempts()[0]["error_code"], "ModelTimeoutError")
        await asyncio.to_thread(time.sleep, 0.2)
        self.assertEqual(len(self.requests), 1)

    async def test_cancelled_task_is_recorded(self):
        self.delay = 0.15
        task = asyncio.create_task(self.run_task())
        for _ in range(100):
            if self.requests:
                break
            await asyncio.sleep(0.005)
        self.assertTrue(self.requests)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.attempts()[0]["status"], "cancelled")
        await asyncio.to_thread(time.sleep, 0.2)
        self.assertEqual(self.attempts()[0]["status"], "cancelled")

    async def test_preflight_blocks_missing_config_budget_and_input(self):
        for changes in ({"model": ""}, {"api_key": ""}, {"budget_amount": None},
                        {"budget_amount": float("nan")}, {"timeout_seconds": 0},
                        {"endpoint": "http://example.com/chat"}, {"endpoint": "https://user:secret@example.com/chat"}):
            with self.assertRaises(ModelConfigurationError):
                await self.run_task(**changes)
        with self.assertRaises(ModelBudgetError):
            await self.run_task(budget_amount=0.0000001)
        with self.assertRaises(ValueError):
            await self.run_task(max_input_bytes=1)
        self.assertEqual(self.requests, [])
        self.assertEqual(self.attempts(), [])

    async def test_unknown_project_cannot_reach_provider(self):
        with self.assertRaises(ProjectNotFound):
            await run_model(self.store, "missing", task="Задание", text="Текст", config=self.config)
        self.assertEqual(self.requests, [])

    async def test_legacy_token_parameter_is_server_configured(self):
        await self.run_task(token_parameter="max_tokens")
        body = self.requests[0][2]
        self.assertEqual(body["max_tokens"], 2048)
        self.assertNotIn("max_completion_tokens", body)

    def test_env_config_and_safe_status(self):
        status = configuration_status(self.config)
        self.assertTrue(status["configured"])
        self.assertNotIn("server-secret", json.dumps(status))
        self.assertNotIn("endpoint", status)
        self.assertNotIn("server-secret", repr(self.config))
        self.assertFalse(configuration_status(ModelConfig.from_env({}))["configured"])
        with self.assertRaises(ModelConfigurationError):
            ModelConfig.from_env({"PM_MODEL_TIMEOUT_SECONDS": "server-secret"})
        env = {"PM_MODEL_PROVIDER": "test", "PM_MODEL_NAME": "explicit", "PM_MODEL_ENDPOINT": self.config.endpoint,
               "PM_MODEL_API_KEY": "secret", "PM_MODEL_BUDGET_AMOUNT": "1"}
        self.assertTrue(configuration_status(ModelConfig.from_env(env))["configured"])


if __name__ == "__main__":
    unittest.main()
