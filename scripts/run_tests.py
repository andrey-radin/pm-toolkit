# <anchor7 module="scripts.run_tests" layer="test" domain="workspace" classifiers="LAYER-TEST, DOMAIN-WORKSPACE" summary="Запускает серверные и фронтенд-тесты одной регрессией ANCHOR7.">
#   <invariant id="INV-VIEW-TESTS-001" requirement="REQ-VIEW-TESTS-001" checks="EXP-VIEW-TESTS-001" accepts="main, run_server, run_frontend" proof="manual">EXP-VIEW-TESTS-001 полный прогон включает node --test с маской tests/*.test.mjs, а фронтенд-тесты читают локальные фикстуры</invariant>
#   <invariant id="INV-CI-001" requirement="REQ-CI-001" checks="EXP-CI-001" accepts="main, run_server, run_frontend" proof="manual">EXP-CI-001 полный прогон серверных и фронтенд-тестов выполняется в CI</invariant>
# </anchor7>
"""Единая регрессия: серверные unittest и фронтенд-тесты прототипа."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _npm() -> str:
    for name in ("npm.cmd", "npm"):
        found = shutil.which(name)
        if found:
            return found
    raise FileNotFoundError("npm не найден в PATH")


def run_server() -> int:
    """Запускает серверные тесты из корня репозитория."""
    return subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=ROOT,
        check=False,
    ).returncode


def run_frontend() -> int:
    """Запускает npm-скрипт тестов прототипа."""
    return subprocess.run(
        [_npm(), "--prefix", "prototype", "test"],
        cwd=ROOT,
        check=False,
    ).returncode


def main() -> int:
    """Останавливается на первом упавшем наборе и возвращает его код."""
    server = run_server()
    if server:
        return server
    return run_frontend()


if __name__ == "__main__":
    raise SystemExit(main())
