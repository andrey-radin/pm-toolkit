# <anchor7 module="pm_toolkit.file_storage" layer="infrastructure" domain="workspace" classifiers="LAYER-INFRASTRUCTURE, DOMAIN-WORKSPACE" summary="Хранит неизменяемые вложения проекта внутри files_root с проверкой пути и SHA-256.">
#   <invariant id="INV-FILE-STORAGE-001" requirement="REQ-PATH-SCOPE-001" checks="EXP-PATH-SCOPE-001" accepts="FileStorage,Attachment,StoredFile,FileNotFound,FileIntegrityError" proof="manual">EXP-PATH-SCOPE-001 вложение пишется только в каталог существующего проекта с id из 32 hex-знаков, а чтение сверяет SHA-256 потоком.</invariant>
# </anchor7>
"""Project-scoped immutable attachment files inside the workspace files root.

Каталоги и вложения получают приватные права POSIX (0o700 и 0o600); на Windows
os.chmod меняет только атрибут read-only, поэтому доступ определяется
наследуемыми ACL.
"""

from __future__ import annotations

import hashlib
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any, Sequence
from uuid import uuid4

from .schemas import utc_now

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_UPLOADS_PER_REQUEST = 20
MAX_TOTAL_UPLOAD_BYTES = 100 * 1024 * 1024
PROJECT_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
DIRECTORY_MODE = 0o700
FILE_MODE = 0o600
POSIX_PERMISSIONS = os.name != "nt"
ORPHAN_MIN_AGE_SECONDS = 24 * 60 * 60
HASH_CHUNK_BYTES = 1024 * 1024


def _apply_private_mode(path: Path, mode: int) -> None:
    """Задаёт приватные права POSIX на путь.

    На Windows os.chmod управляет только атрибутом read-only, а остальные биты
    игнорируются, поэтому там вызов пропускается: доступ задают наследуемые ACL.
    Тома Docker и подключённые каталоги могут не поддерживать смену прав; это
    не должно мешать запуску, доступ там задаёт само монтирование.
    """
    if not POSIX_PERMISSIONS:
        return
    try:
        os.chmod(path, mode)
    except OSError:
        pass


@dataclass(frozen=True)
class Attachment:
    name: str
    content_type: str
    content: bytes


@dataclass(frozen=True)
class StoredFile:
    path: Path
    name: str
    sha256: str


class FileNotFound(Exception):
    """A project-scoped attachment is missing."""


class FileIntegrityError(Exception):
    """A stored attachment no longer matches its saved SHA-256 digest."""


class FileStorage:
    """Неизменяемые вложения в каталогах проектов внутри одного files_root."""

    def __init__(self, files_root: Path) -> None:
        self.root = Path(files_root)
        self.root.mkdir(parents=True, exist_ok=True)
        _apply_private_mode(self.root, DIRECTORY_MODE)

    def project_directory(self, project_id: str) -> Path:
        """Возвращает каталог проекта только для идентификатора из 32 hex-знаков внутри root."""
        if not PROJECT_ID_PATTERN.fullmatch(project_id):
            raise FileNotFound
        root = self.root.resolve()
        project_dir = (root / project_id).resolve()
        if project_dir.parent != root:
            raise FileNotFound
        return project_dir

    @staticmethod
    def check_batch(attachments: Sequence[Attachment]) -> None:
        if len(attachments) > MAX_UPLOADS_PER_REQUEST:
            raise ValueError(f"За один раз можно загрузить не более {MAX_UPLOADS_PER_REQUEST} файлов")
        total = sum(len(file.content) for file in attachments)
        if total > MAX_TOTAL_UPLOAD_BYTES:
            raise ValueError("Общий размер файлов превышает 100 МиБ")
        if any(len(file.content) > MAX_UPLOAD_BYTES for file in attachments):
            raise ValueError("Размер одного файла не должен превышать 50 МиБ")

    @staticmethod
    def _safe_original_name(name: str) -> str:
        base = PureWindowsPath(name.replace("/", "\\")).name
        base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip(" .")
        return (base or "вложение.bin")[:240]

    def prepare(self, project_id: str, attachment: Attachment) -> tuple[dict[str, Any], Path]:
        if len(attachment.content) > MAX_UPLOAD_BYTES:
            raise ValueError("Файл превышает ограничение 50 МиБ")
        file_id = uuid4().hex
        name = self._safe_original_name(attachment.name)
        digest = hashlib.sha256(attachment.content).hexdigest()
        project_dir = self.project_directory(project_id)
        created_directory = not project_dir.exists()
        final_path = project_dir / f"{file_id}.blob"
        temp_path = project_dir / f".{file_id}.tmp"
        try:
            project_dir.mkdir(parents=True, exist_ok=True)
            _apply_private_mode(project_dir, DIRECTORY_MODE)
            with temp_path.open("xb") as output:
                _apply_private_mode(temp_path, FILE_MODE)
                output.write(attachment.content)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temp_path, final_path)
            _apply_private_mode(final_path, FILE_MODE)
        except BaseException:
            temp_path.unlink(missing_ok=True)
            final_path.unlink(missing_ok=True)
            if created_directory:
                self._remove_empty_directory(project_dir)
            raise
        metadata = {
            "file_id": file_id,
            "relative_path": f"{project_id}/{file_id}.blob",
            "original_name": name,
            "content_type": (attachment.content_type or "application/octet-stream")[:255],
            "size": len(attachment.content),
            "sha256": digest,
            "created_at": utc_now(),
        }
        return metadata, final_path

    def verify(self, relative_path: str, expected_sha256: str) -> Path:
        """Возвращает путь вложения, если он внутри root и совпадает по SHA-256."""
        root = self.root.resolve()
        candidate = (root / relative_path).resolve()
        if root not in candidate.parents or not candidate.is_file():
            raise FileNotFound(relative_path)
        digest = hashlib.sha256()
        try:
            with candidate.open("rb") as stream:
                for chunk in iter(lambda: stream.read(HASH_CHUNK_BYTES), b""):
                    digest.update(chunk)
        except OSError as exc:
            raise FileNotFound(relative_path) from exc
        if digest.hexdigest() != expected_sha256:
            raise FileIntegrityError(relative_path)
        return candidate

    def discard(self, path: Path) -> None:
        path.unlink(missing_ok=True)
        self._remove_empty_directory(path.parent)

    def collect_orphans(self, known: set[str], *, min_age_seconds: int = ORPHAN_MIN_AGE_SECONDS) -> int:
        """Удаляет файлы без записи в реестре, только если они старше порога."""
        cutoff = time.time() - min_age_seconds
        removed = 0
        for directory in self.root.iterdir():
            if not directory.is_dir() or not PROJECT_ID_PATTERN.fullmatch(directory.name):
                continue
            for path in directory.iterdir():
                if not path.is_file() or f"{directory.name}/{path.name}" in known:
                    continue
                try:
                    stale = path.stat().st_mtime <= cutoff
                except OSError:
                    continue
                if stale:
                    path.unlink(missing_ok=True)
                    removed += 1
            self._remove_empty_directory(directory)
        return removed

    @staticmethod
    def _remove_empty_directory(directory: Path) -> None:
        """Удаляет каталог, только если он остался пустым после сбоя."""
        try:
            directory.rmdir()
        except OSError:
            pass
