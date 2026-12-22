# Folder map: src/pm_toolkit

This file is context for an agent that is about to edit this folder.  The
generated block below is rendered from the module headers; edit text outside
the block, then run `anchor7 maps --write`.

<!-- ANCHOR7-GENERATED:BEGIN -->
<!-- ANCHOR7-MAP: generated from module headers; run `anchor7 maps --write` after editing a header -->
| Module | File | Layer | Invariants | Summary |
| --- | --- | --- | --- | --- |
| `pm_toolkit.__init__` | `src/pm_toolkit/__init__.py` | application | `INV-FOUNDATION-PACKAGE-001` | Пакет локального рабочего пространства PM Toolkit и точка сборки проектных модулей. |
| `pm_toolkit.app` | `src/pm_toolkit/app.py` | interface | `INV-FOUNDATION-API-001`, `INV-API-BODY-LIMIT-001` | Предоставляет локальный API для проектов, источников, оригиналов файлов и истории редакций. |
| `pm_toolkit.file_storage` | `src/pm_toolkit/file_storage.py` | infrastructure | `INV-FILE-STORAGE-001` | Хранит неизменяемые вложения проекта внутри files_root с проверкой пути и SHA-256. |
| `pm_toolkit.guide_releases` | `src/pm_toolkit/guide_releases.py` | application | `INV-GUIDE-RELEASE-001` | Собирает из сохранённого проекта отдельные неизменяемые выпуски DOCX и PDF. |
| `pm_toolkit.materials` | `src/pm_toolkit/materials.py` | application | `INV-H34-001`, `INV-H34-002`, `INV-H35-001`, `INV-H36-001`, `INV-H37-001` | Извлекает текст и строки таблиц из локальных материалов, отмечает страницы для сверки. |
| `pm_toolkit.model_attempts` | `src/pm_toolkit/model_attempts.py` | application | `INV-MODEL-ATTEMPT-001` | Ведёт журнал попыток модели: запись до вызова, однократное завершение и чтение истории. |
| `pm_toolkit.model_ledger` | `src/pm_toolkit/model_ledger.py` | application | `INV-MODEL-LEDGER-001` | Записывает попытку и версию задания до вызова исполнителя и сохраняет каждый успешный или неуспешный исход. |
| `pm_toolkit.model_runner` | `src/pm_toolkit/model_runner.py` | application | `INV-CLOSEOUT-MODELS-001` | Исполняет серверные задания моделей через ограниченный HTTP и журналирует каждую попытку. |
| `pm_toolkit.schemas` | `src/pm_toolkit/schemas.py` | contract | `INV-FOUNDATION-SCHEMA-001`, `INV-MODEL-SCHEMA-001`, `INV-SCOPE-SCHEMA-001`, `INV-CHOICE-001`, `INV-CODE-EVIDENCE-001`, `INV-HANDOFF-001`, `INV-ACCEPTANCE-001`, `INV-PAGES-001`, `INV-TRACKER-001`, `INV-H34-REPORT-001` | Проверяет входные данные проектов, исходников, встреч и попыток по ограниченному контракту API. |
| `pm_toolkit.state_merge` | `src/pm_toolkit/state_merge.py` | application | `INV-STATE-MERGE-001` | Чистые правила слияния состояния при восстановлении исторической редакции. |
| `pm_toolkit.store` | `src/pm_toolkit/store.py` | infrastructure | `INV-FOUNDATION-STORE-001`, `INV-OFFER-STORE-001`, `INV-CHOICE-STORE-001`, `INV-CODE-EVIDENCE-STORE-001`, `INV-PAGES-STORE-001`, `INV-STORE-RESTORE-001`, `INV-PATH-SCOPE-001` | Связывает проекты, неизменяемые исходники, редакции и попытки через локальный SQLite и отдельные файлы проекта. |
<!-- ANCHOR7-GENERATED:END -->
