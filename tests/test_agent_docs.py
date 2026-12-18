"""Механические проверки агентских инструкций.

Проверяет то, что раньше держалось на доверии к прозе: существование путей и
команд, отсутствие дублей и бюджет размера. Запускается обычной регрессией.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import anchor_cycle

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {".venv", "node_modules", ".git", "__pycache__", ".anchor7"}


def _agent_files() -> list[Path]:
    result = []
    for directory, dirs, files in os.walk(ROOT):
        dirs[:] = [name for name in dirs if name not in EXCLUDED]
        if "AGENTS.md" in files:
            result.append(Path(directory) / "AGENTS.md")
    return sorted(result)


AGENTS = _agent_files()
INLINE_CODE = re.compile(r"`([^`\n]+)`")
FENCED_CODE = re.compile(r"^```[^\n]*\n(.*?)^```", re.M | re.S)
GENERATED = re.compile(
    r"<!-- ANCHOR7-GENERATED:BEGIN -->.*?<!-- ANCHOR7-GENERATED:END -->", re.S
)
FILE_EXT = re.compile(
    r"\.(md|toml|xml|json|ya?ml|py|tsx?|js|css|html|txt|xlsx|docx|pdf)$", re.IGNORECASE
)
SKIP_PREFIXES = ("python", "pip", "npm", "anchor7", "git", "docker", "cd ", "uv ", "$")


def _spans(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return INLINE_CODE.findall(FENCED_CODE.sub("", text)) + [
        line.strip()
        for block in FENCED_CODE.findall(text)
        for line in block.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def _authored(text: str) -> str:
    return GENERATED.sub("", text)


def _path_candidates(span: str) -> list[str]:
    """Отбирает из кода токены, похожие на конкретный путь репозитория."""
    token = span.strip().strip(".,;:")
    if not token or " " in token or any(ch in token for ch in "<>*|=\"'"):
        return []
    if token.startswith(SKIP_PREFIXES) or "://" in token or token.startswith("-"):
        return []
    if ":" in token and not re.match(r"^[A-Za-z]:/", token):
        return []
    normalized = token.replace("\\", "/").removeprefix("./")
    is_dir = normalized.endswith("/")
    if not (is_dir or "/" in normalized or FILE_EXT.search(normalized)):
        return []
    if FILE_EXT.search(normalized) or is_dir:
        return [normalized]
    return []


def _exists(candidate: str, doc: Path) -> bool:
    target = candidate.rstrip("/")
    for base in (ROOT, doc.parent):
        if (base / target).exists():
            return True
    return False


def _python_target(span: str) -> str | None:
    match = re.match(
        r'(?:python(?:3(?:\.\d+)?)?|(?:\.?[/\\])?[\w./\\-]*python\.exe)\s+([\w./\\-]+\.py)\b',
        span,
    )
    return match.group(1).replace("\\", "/") if match else None


def _anchor_subcommand(span: str) -> str | None:
    match = re.search(r"\banchor7\s+(.+)", span)
    if not match:
        return None
    tokens = iter(match.group(1).split())
    for token in tokens:
        if token in {"--config", "--format"}:
            next(tokens, None)
        elif not token.startswith("-"):
            return token
    return None


class AgentDocsTest(unittest.TestCase):
    def test_referenced_paths_exist(self) -> None:
        missing = []
        for doc in AGENTS:
            for span in _spans(doc):
                for candidate in _path_candidates(span):
                    if not _exists(candidate, doc):
                        missing.append(f"{doc.relative_to(ROOT)}: {candidate}")
        self.assertEqual(missing, [], "Битые ссылки на пути:\n" + "\n".join(missing))

    @unittest.skipUnless(
        importlib.util.find_spec("anchor7") is not None,
        "ANCHOR7 is the owner's development tool and may be absent",
    )
    def test_anchor7_subcommands_exist(self) -> None:
        help_text = subprocess.run(
            [sys.executable, "-m", "anchor7", "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        ).stdout
        known = set(re.findall(r"[a-z][a-z0-9-]+", help_text.split("positional arguments:")[1].split("options:")[0]))
        used = set()
        for doc in AGENTS:
            for span in _spans(doc):
                command = _anchor_subcommand(span)
                if command:
                    used.add(command)
        used.update(_anchor_subcommand("anchor7 " + " ".join(command)) for _, command in [*anchor_cycle.STEPS, anchor_cycle.ACCEPT])
        self.assertEqual(sorted(used - known), [], "Неизвестные подкоманды anchor7")

    def test_python_commands_target_existing_files(self) -> None:
        missing = []
        for doc in AGENTS:
            for span in _spans(doc):
                target = _python_target(span)
                if target is None:
                    continue
                if not any((base / target).exists() for base in (doc.parent, ROOT)):
                    missing.append(f"{doc.relative_to(ROOT)}: {span}")
        self.assertEqual(missing, [], "Команды указывают на отсутствующие файлы:\n" + "\n".join(missing))

    def test_instruction_size_budget(self) -> None:
        limits = {
            ROOT / "AGENTS.md": 3000,
        }
        for doc in AGENTS:
            limit = limits.get(doc, 400)
            text = doc.read_text(encoding="utf-8")
            text = _authored(text)
            self.assertLessEqual(
                len(text.encode("utf-8")), limit, f"{doc.relative_to(ROOT)}: бюджет {limit} байт"
            )

    def test_no_duplicated_hand_written_lines(self) -> None:
        seen: dict[str, list[str]] = {}
        for doc in AGENTS:
            for line in _authored(doc.read_text(encoding="utf-8")).splitlines():
                normalized = " ".join(line.split())
                if len(normalized) >= 80 and not normalized.startswith(("#", "<!--", "|")):
                    seen.setdefault(normalized, []).append(str(doc.relative_to(ROOT)))
        duplicates = {line: docs for line, docs in seen.items() if len(set(docs)) > 1}
        self.assertEqual(duplicates, {}, "Одна и та же инструкция в нескольких файлах")

    def test_command_extraction_covers_documented_shell_forms(self) -> None:
        for command in ("python scripts/check.py arg", r".\.venv\Scripts\python.exe scripts/check.py --accept"):
            self.assertEqual(_python_target(command), "scripts/check.py")
        self.assertEqual(_anchor_subcommand("anchor7 --strict --format json accept --compact"), "accept")
        self.assertEqual(_anchor_subcommand(r".\.venv\Scripts\python.exe -m anchor7 handoff list"), "handoff")
        self.assertIsNone(_python_target("python -m unittest tests"))

    def test_missing_local_path_cannot_match_unrelated_file(self) -> None:
        self.assertFalse(_exists("pipeline.md", ROOT / "AGENTS.md"))
        self.assertFalse(_exists("nonexistent/__pycache__/missing.py", ROOT / "AGENTS.md"))


class AnchorCycleTest(unittest.TestCase):
    def test_failure_stops_before_regression_and_preserves_exit_code(self) -> None:
        with patch.object(anchor_cycle.subprocess, "run") as run:
            run.return_value.returncode = 7
            self.assertEqual(anchor_cycle.main(["--accept"]), 7)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][-1], "doctor")

    def test_accept_runs_only_after_all_required_steps(self) -> None:
        with patch.object(anchor_cycle.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertEqual(anchor_cycle.main(["--accept"]), 0)
        commands = [call.args[0][3:] for call in run.call_args_list]
        self.assertEqual(commands, [
            ["doctor"], ["expectations"], ["maps", "--write"], ["regression"],
            ["smoke"], ["--strict", "check"],
            ["--strict", "--format", "json", "accept", "--compact"],
        ])

    def test_unknown_option_cannot_silently_start_cycle(self) -> None:
        with patch.object(anchor_cycle.subprocess, "run") as run:
            with self.assertRaises(SystemExit) as error:
                anchor_cycle.main(["--acept"])
        self.assertEqual(error.exception.code, 2)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
