# Схемы в руководстве: контракт guide_builder

Сгенерированная схема для руководства — это обычный рисунок `figure` в манифесте. Отдельного типа или кода для неё нет: путь, подпись и проверки те же, что у скриншота.

## Соглашение о путях

- Корень изображений задаёт параметр `--screens` при сборке.
- Схемы лежат по пути `diagrams/<slug>.png` внутри этого корня.
- Исходник рядом: `diagrams/<slug>.json` (описание схемы) и, если нужно, `diagrams/<slug>.svg`.
- Имя файла стабильно: схему перерисовывают поверх той же PNG, подпись в манифесте не меняется.
- Если на рисунок ссылаются из текста, номер указывают в `xref`.

## Пример манифеста

```yaml
title: Руководство проекта «Маяк»
content:
  - h1: Архитектура решения
  - body: Схема показывает контур приложения и внешние зависимости.
  - figure:
      file: diagrams/pm-toolkit-c4.png
      caption: Контур приложения PM Toolkit
  - xref: [1]
```

## Сборка выпуска

```powershell
.\.venv\Scripts\python.exe src/pm_toolkit/guide_builder/workspace.py `
  --content content.yaml --screens screens --output-dir release-1
```

`figure.file` разрешается относительно `screens`; каталог `release-1` должен ещё не существовать.

## Как получить PNG из JSON

В клоне fireworks-tech-graph (навык в репозиторий не входит):

```powershell
python scripts/fireworks.py validate architecture diagrams/pm-toolkit-c4.json
python scripts/fireworks.py render architecture diagrams/pm-toolkit-c4.json diagrams/pm-toolkit-c4.svg --report layout.json
python scripts/fireworks.py check diagrams/pm-toolkit-c4.svg
node scripts/svg2png.js diagrams
```

`svg2png.js` требует `puppeteer-core` и установленный Chrome. Альтернатива — `python scripts/fireworks.py export-png` при наличии `cairosvg` или `rsvg-convert`. Готовые PNG и JSON пилота лежат в [docs/adr/assets](../adr/assets).

## Что гарантирует выпуск

- В изолированный выпуск копируются только упомянутые в манифесте файлы; абсолютные пути и `..` отклоняются.
- SHA-256 манифеста, шаблона и рисунков считается до сборки и сверяется после: перерисовка PNG во время выпуска отменяет результат.
- `inspect_docx` проверяет, что число SEQ совпадает с числом рисунков, закладка `ris_N` единственная, подпись на месте, встроенное изображение попиксельно равно исходнику, а `xref` указывают на существующие рисунки.
- Ошибка не публикует частичный выпуск: прежний DOCX/PDF сохраняется, а запись результата помечается `failed`.

## Границы

- Выпуск из приложения (`guide_releases`) пока текстовый: он собирает только главы и не передаёт изображения. Для схем в выпуске из приложения нужен собственный PNG-ассет проекта (схема, хранилище, API, интерфейс) — это отдельная задача.
- Схему не рендерят во время выпуска: PNG считается заранее и фиксируется как вход, иначе сборка станет медленной и недетерминированной.
- DOCX принимает PNG/JPEG, но не SVG: в руководство всегда идёт растровый экспорт.
