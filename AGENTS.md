# PM Toolkit для веб-студии

Рабочие документы — на русском. PM Toolkit — единое приложение: сервер и сборщик руководств в `src/pm_toolkit`, интерфейс в `prototype`, скрипты в `scripts`, тесты в `tests`, примеры в `docs/examples`. Встроенных legacy-сервисов и подмодулей нет; код прежних инструментов в публикуемый срез не входит. Задания для моделей храните в файлах или настройках и с первого вызова учитывайте стоимость и время ответа.

## Разработка и ANCHOR7

`anchor7` — это `python -m anchor7` из проектной `.venv` (без активации в PowerShell: `.\.venv\Scripts\python.exe -m anchor7`). До кода запишите требования в `anchor/codes.xml` и наблюдаемые результаты в `anchor/expectations.xml`, затем прочитайте `anchor.toml` и ближайшую карту модуля.

Весь цикл одной командой (doctor → expectations → maps --write → regression → smoke → strict check; с `--accept` добавляется приёмка):

```powershell
.\.venv\Scripts\python.exe scripts/anchor_cycle.py --accept
```

При ошибке остановитесь на упавшем шаге и устраните причину; после правок XML приёмку повторите. При CY05 рецензент сам сверяет `citations[target].cited`, `events` и `latest_regression` со смыслом доказательств (включая отказы) и обосновывает вердикты для текущего кандидата и `run`. Для независимой приёмки нужен `anchor7 accept --require-attestation` с `ANCHOR7_TRUST_GITHUB` вне проекта; успех — только код выхода 0.

Механические проверки инструкций (конкретные пути, цели Python-команд, подкоманды ANCHOR7, размер и дословные дубли) — `tests/test_agent_docs.py`, входят в регрессию.

Каждая задача: в начале `anchor7 handoff list`, при продолжении — `anchor7 handoff resume <имя>`. Имя сохраняйте (`default` — для последовательной работы, параллельным задачам — разные). Перед финальным ответом: `anchor7 handoff save <имя>`, затем `anchor7 handoff resume <имя>`; при `STALE` сверьте заметки с файлами и доказательствами, сохраните и проверьте снова.
