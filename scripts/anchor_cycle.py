"""Единый цикл ANCHOR7: doctor, expectations, maps, regression, smoke, check.

Заменяет пошаговую инструкцию из AGENTS.md одной командой. Останавливается на
первом упавшем шаге и возвращает его код выхода.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STEPS: list[tuple[str, list[str]]] = [
    ("doctor", ["doctor"]),
    ("expectations", ["expectations"]),
    ("maps", ["maps", "--write"]),
    ("regression", ["regression"]),
    ("smoke", ["smoke"]),
    ("check", ["--strict", "check"]),
]

ACCEPT: tuple[str, list[str]] = ("accept", ["--strict", "--format", "json", "accept", "--compact"])


def main(argv: list[str] | None = None) -> int:
    """Выполняет шаги по порядку; --accept добавляет финальную приёмку."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accept", action="store_true", help="добавить строгую приёмку")
    args = parser.parse_args(argv)
    steps = [*STEPS, ACCEPT] if args.accept else STEPS
    for name, command in steps:
        print(f"\n== anchor7 {name} ==", flush=True)
        code = subprocess.run(
            [sys.executable, "-m", "anchor7", *command], cwd=ROOT, check=False
        ).returncode
        if code:
            print(f"Цикл остановлен на шаге «{name}» (код {code}).", file=sys.stderr)
            return code
    print("\nЦикл ANCHOR7 пройден.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
