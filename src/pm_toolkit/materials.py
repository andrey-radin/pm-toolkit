# <anchor7 module="pm_toolkit.materials" layer="application" domain="workspace" classifiers="LAYER-APPLICATION, DOMAIN-WORKSPACE" summary="Извлекает текст и строки таблиц из локальных материалов, отмечает страницы для сверки.">
#   <invariant id="INV-H34-001" requirement="REQ-H34-001" checks="EXP-H34-001" accepts="extract_material" proof="manual">EXP-H34-001 оба пути импорта сохраняют текст, предупреждения и оригинал</invariant>
#   <invariant id="INV-H34-002" requirement="REQ-H34-002" checks="EXP-H34-002" accepts="extract_material" proof="manual">EXP-H34-002 DOCX и встроенный JSON извлекаются без выполнения скриптов и без изображений</invariant>
#   <invariant id="INV-H35-001" requirement="REQ-H35-001" checks="EXP-H35-001" accepts="extract_material" proof="manual">EXP-H35-001 сканы и таблицы имеют привязку к странице, пустые страницы отмечены</invariant>
#   <invariant id="INV-H36-001" requirement="REQ-H36-001" checks="EXP-H36-001" accepts="extract_material" proof="manual">EXP-H36-001 PPTX и XLSX разбираются родным XML без макросов, внешних зависимостей и доверия к размеру из архива</invariant>
#   <invariant id="INV-H37-001" requirement="REQ-H37-001" checks="EXP-H37-001" accepts="extract_material" proof="manual">EXP-H37-001 вложенные таблицы, колонтитулы, сноски и комментарии DOCX, ссылки PDF и осторожный OCR отмечены в отчёте</invariant>
# </anchor7>
"""Local extraction for immutable project sources."""

import io
import json
import os
import posixpath
import re
import sys
import zipfile
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from threading import Lock
from xml.etree import ElementTree

import pymupdf
from bs4 import BeautifulSoup

from .schemas import ImportReport

_pdf_lock = Lock()
_text_limit = 2_000_000
_word = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
_drawing = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
_presentation = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
_sheet = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
_relationship = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
_package_rel = '{http://schemas.openxmlformats.org/package/2006/relationships}'
_embedded = re.compile(r'window\.(__[A-Za-z0-9_]+__)\s*=\s*')
_ZIP_XML_LIMIT = 20_000_000


def _clean_embedded(value):
    if isinstance(value, dict):
        return {key: _clean_embedded(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clean_embedded(item) for item in value]
    if isinstance(value, str):
        if value.startswith('data:'):
            return '[встроенное изображение пропущено]'
        if len(value) > 20_000:
            return value[:20_000] + '…'
    return value


def _embedded_html(soup, report: ImportReport) -> str:
    found: list[tuple[str, str]] = []
    for script in soup.find_all('script'):
        raw = script.string or script.get_text() or ''
        payloads = []
        if 'json' in (script.get('type') or '').lower():
            try:
                payloads.append(('JSON', json.loads(raw)))
            except ValueError:
                continue
        else:
            for match in _embedded.finditer(raw):
                try:
                    value, _ = json.JSONDecoder().raw_decode(raw, match.end())
                except ValueError:
                    continue
                payloads.append((match.group(1), value))
        for name, value in payloads:
            encoded = json.dumps(_clean_embedded(value), ensure_ascii=False)
            if all(encoded != item for _, item in found):
                found.append((name, encoded))
    if not found:
        return ''
    report.warnings.append(
        'Встроенные данные извлечены: ' + ', '.join(name for name, _ in found) + '. Проверьте полноту в оригинале.'
    )
    return '\n\n'.join(f'[Встроенные данные {name}]\n{value}' for name, value in found)


def _docx_paragraph(paragraph) -> str:
    chunks = []
    for node in paragraph.iter():
        if node.tag == _word + 't':
            chunks.append(node.text or '')
        elif node.tag == _word + 'tab':
            chunks.append('\t')
        elif node.tag in {_word + 'br', _word + 'cr'}:
            chunks.append('\n')
    return ''.join(chunks).strip()


def _docx_cell_blocks(container, chunks: list[str], report: ImportReport, count: list[int]) -> None:
    """Собирает содержимое ячейки по порядку, разворачивая вложенные таблицы в строки."""
    for child in container:
        if child.tag == _word + 'p':
            text = _docx_paragraph(child)
            if text:
                chunks.append(text)
        elif child.tag == _word + 'tbl':
            count[0] += 1
            number = count[0]
            rows = _docx_table_rows(child, report, count)
            if any(row.strip(' |') for row in rows):
                chunks.append(f'[Вложенная таблица {number}] ' + ' / '.join(rows))
                report.warnings.append(
                    f'Вложенная таблица {number} в DOCX развёрнута в строки — сверьте с оригиналом.'
                )
        elif child.tag == _word + 'sdt':
            content = child.find(_word + 'sdtContent')
            if content is not None:
                _docx_cell_blocks(content, chunks, report, count)


def _docx_table_rows(table, report: ImportReport, count: list[int]) -> list[str]:
    rows = []
    for row in table.findall(_word + 'tr'):
        cells = []
        for cell in row.findall(_word + 'tc'):
            chunks: list[str] = []
            _docx_cell_blocks(cell, chunks, report, count)
            cells.append(' '.join(chunks))
        rows.append(' | '.join(cells))
    return rows


def _docx_blocks(container, parts: list[str], report: ImportReport, count: list[int]) -> None:
    for child in container:
        if child.tag == _word + 'p':
            text = _docx_paragraph(child)
            if text:
                parts.append(text)
        elif child.tag == _word + 'tbl':
            count[0] += 1
            number = count[0]
            rows = _docx_table_rows(child, report, count)
            if any(row.strip(' |') for row in rows):
                parts.append(f'[Таблица {number}]\n' + '\n'.join(rows))
                report.warnings.append(f'Таблица {number} в DOCX — сверьте строки и ячейки с оригиналом.')
        elif child.tag == _word + 'sdt':
            content = child.find(_word + 'sdtContent')
            if content is not None:
                _docx_blocks(content, parts, report, count)


_DOCX_XML_LIMIT = 20_000_000


def _read_docx_xml(archive: zipfile.ZipFile) -> bytes:
    """Читает word/document.xml с пределом фактического размера, не доверяя заголовку zip."""
    chunks: list[bytes] = []
    total = 0
    with archive.open('word/document.xml') as entry:
        while chunk := entry.read(1_048_576):
            total += len(chunk)
            if total > _DOCX_XML_LIMIT:
                raise ValueError('Слишком большой документ')
            chunks.append(chunk)
    return b''.join(chunks)


def _docx_extra(archive: zipfile.ZipFile, report: ImportReport, count: list[int]) -> list[str]:
    """Добавляет колонтитулы, сноски, концевые сноски и комментарии без потери оригинала."""
    parts: list[str] = []
    budget = [_ZIP_XML_LIMIT]
    names = set(archive.namelist())

    def read(name: str):
        return _xml_root(archive, name, budget)

    headers: list[str] = []
    footers: list[str] = []
    if 'word/_rels/document.xml.rels' in names:
        try:
            rels = read('word/_rels/document.xml.rels')
        except (KeyError, ValueError):
            rels = None
            report.warnings.append('Связи DOCX не прочитаны — колонтитулы пропущены.')
        if rels is not None:
            for rel in rels.findall(_package_rel + 'Relationship'):
                target = _part_target('word', rel.get('Target') or '')
                kind = (rel.get('Type') or '').rsplit('/', 1)[-1]
                if target not in names:
                    continue
                if kind == 'header' and target not in headers:
                    headers.append(target)
                elif kind == 'footer' and target not in footers:
                    footers.append(target)
    seen: set[str] = set()
    for label, targets in (('Колонтитул', headers), ('Нижний колонтитул', footers)):
        for name in targets:
            try:
                root = read(name)
            except (KeyError, ValueError):
                report.warnings.append(f'{label} DOCX не прочитан.')
                continue
            blocks: list[str] = []
            _docx_blocks(root, blocks, report, count)
            text = ' '.join(blocks).strip()
            if text and text not in seen:
                seen.add(text)
                parts.append(f'[{label}] {text}')
    for name, label in (('word/footnotes.xml', 'Сноска'), ('word/endnotes.xml', 'Концевая сноска'),
                        ('word/comments.xml', 'Комментарий')):
        if name not in names:
            continue
        try:
            root = read(name)
        except (KeyError, ValueError):
            report.warnings.append(f'{label} DOCX не прочитан.')
            continue
        for item in root:
            if item.get(_word + 'type'):
                continue
            blocks = []
            _docx_blocks(item, blocks, report, count)
            text = ' '.join(blocks).strip()
            if not text:
                continue
            number = item.get(_word + 'id') or '?'
            author = item.get(_word + 'author')
            suffix = f', автор: {author}' if author and label == 'Комментарий' else ''
            parts.append(f'[{label} {number}{suffix}] {text}')
    return parts


def _docx(data: bytes, report: ImportReport) -> str:
    report.method = 'DOCX'
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError('DOCX недоступен') from exc
    with archive:
        try:
            xml = _read_docx_xml(archive)
        except KeyError as exc:
            raise ValueError('DOCX недоступен') from exc
        if b'<!DOCTYPE' in xml or b'<!ENTITY' in xml:
            raise ValueError('DOCX недоступен')
        try:
            root = ElementTree.fromstring(xml)
        except ElementTree.ParseError as exc:
            raise ValueError('DOCX недоступен') from exc
        body = root.find(_word + 'body')
        if body is None:
            raise ValueError('DOCX недоступен')
        parts: list[str] = []
        count = [0]
        _docx_blocks(body, parts, report, count)
        parts.extend(_docx_extra(archive, report, count))
    return '\n'.join(parts)


def _zip_xml(archive: zipfile.ZipFile, name: str, budget: list[int]) -> bytes:
    """Читает XML из архива с общим бюджетом фактических байтов, не доверяя заголовку."""
    with archive.open(name) as entry:
        chunks: list[bytes] = []
        total = 0
        while chunk := entry.read(1_048_576):
            total += len(chunk)
            if total > budget[0]:
                raise ValueError('Слишком большой документ')
            chunks.append(chunk)
    data = b''.join(chunks)
    budget[0] -= len(data)
    return data


def _xml_root(archive: zipfile.ZipFile, name: str, budget: list[int]):
    xml = _zip_xml(archive, name, budget)
    lowered = xml.lower()
    if b'<!doctype' in lowered or b'<!entity' in lowered:
        raise ValueError('XML недоступен')
    try:
        return ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        raise ValueError('XML недоступен') from exc


def _part_target(base: str, target: str) -> str:
    if target.startswith('/'):
        return posixpath.normpath(target.lstrip('/'))
    return posixpath.normpath(posixpath.join(base, target))


def _pptx_slide_names(archive: zipfile.ZipFile, budget: list[int], names: list[str]) -> list[str]:
    try:
        presentation = _xml_root(archive, 'ppt/presentation.xml', budget)
    except (KeyError, ValueError) as exc:
        raise ValueError('PPTX недоступен') from exc
    if presentation.tag != _presentation + 'presentation':
        raise ValueError('PPTX недоступен')
    targets: dict[str, str] = {}
    try:
        rels = _xml_root(archive, 'ppt/_rels/presentation.xml.rels', budget)
    except KeyError:
        rels = None
    if rels is not None:
        for rel in rels.findall(_package_rel + 'Relationship'):
            rid, target = rel.get('Id'), rel.get('Target')
            if rid and target:
                targets[rid] = _part_target('ppt', target)
    available = set(names)
    ordered: list[str] = []
    for slide in presentation.findall(f'{_presentation}sldIdLst/{_presentation}sldId'):
        target = targets.get(slide.get(_relationship + 'id'))
        if target and target in available and target not in ordered:
            ordered.append(target)
    if ordered:
        return ordered
    indexed = []
    for name in names:
        match = re.match(r'ppt/slides/slide(\d+)\.xml$', name)
        if match:
            indexed.append((int(match.group(1)), name))
    return [name for _, name in sorted(indexed)]


def _drawing_paragraph(paragraph) -> str:
    chunks = []
    for node in paragraph.iter():
        if node.tag == _drawing + 't':
            chunks.append(node.text or '')
        elif node.tag == _drawing + 'br':
            chunks.append('\n')
        elif node.tag == _drawing + 'tab':
            chunks.append('\t')
    return ''.join(chunks).strip()


def _pptx_table(table, slide: int, parts: list[str], report: ImportReport, count: list[int]) -> None:
    count[0] += 1
    rows = []
    for row in table.findall(_drawing + 'tr'):
        cells = []
        for cell in row.findall(_drawing + 'tc'):
            body = cell.find(_drawing + 'txBody')
            paragraphs = body.findall(_drawing + 'p') if body is not None else []
            cells.append(' '.join(filter(None, (_drawing_paragraph(p) for p in paragraphs))))
        rows.append(' | '.join(cells))
    if any(row.strip(' |') for row in rows):
        parts.append(f'[Таблица {count[0]}]\n' + '\n'.join(rows))
        report.warnings.append(f'Слайд {slide} — сверьте таблицу {count[0]} с оригиналом.')


def _pptx_shapes(container, slide: int, parts: list[str], report: ImportReport, count: list[int]) -> None:
    for shape in container:
        if shape.tag == _presentation + 'sp':
            body = shape.find(_presentation + 'txBody')
            if body is not None:
                text = '\n'.join(filter(None, (_drawing_paragraph(p) for p in body.findall(_drawing + 'p'))))
                if text:
                    parts.append(text)
        elif shape.tag == _presentation + 'grpSp':
            _pptx_shapes(shape, slide, parts, report, count)
        elif shape.tag == _presentation + 'graphicFrame':
            table = shape.find('.//' + _drawing + 'tbl')
            if table is not None:
                _pptx_table(table, slide, parts, report, count)
            else:
                paragraphs = [_drawing_paragraph(p) for p in shape.findall('.//' + _drawing + 'p')]
                text = '\n'.join(filter(None, paragraphs))
                if text:
                    parts.append(text)


def _pptx(data: bytes, report: ImportReport) -> str:
    report.method = 'PPTX'
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            budget = [_ZIP_XML_LIMIT]
            names = archive.namelist()
            slides = _pptx_slide_names(archive, budget, names)
            if any(name.startswith('ppt/media/') for name in names):
                report.warnings.append('В PPTX есть изображения — возможный текст внутри них не извлечён.')
            report.pages = len(slides)
            parts: list[str] = []
            count = [0]
            for index, name in enumerate(slides, 1):
                root = _xml_root(archive, name, budget)
                if root.tag != _presentation + 'sld':
                    raise ValueError('PPTX недоступен')
                slide_parts: list[str] = []
                tree = root.find(f'{_presentation}cSld/{_presentation}spTree')
                if tree is not None:
                    _pptx_shapes(tree, index, slide_parts, report, count)
                content = '\n'.join(slide_parts).strip()
                if content:
                    report.extracted += 1
                    parts.append(f'[Слайд {index}]\n{content}')
            return '\n\n'.join(parts)
    except (zipfile.BadZipFile, KeyError, OSError) as exc:
        raise ValueError('PPTX недоступен') from exc


def _xlsx_rich(node) -> str:
    chunks = []
    for child in node:
        if child.tag == _sheet + 't':
            chunks.append(child.text or '')
        elif child.tag not in {_sheet + 'rPh', _sheet + 'phoneticPr'}:
            chunks.append(_xlsx_rich(child))
    return ''.join(chunks)


def _format_code(code: str) -> str:
    stripped = re.sub(r'"[^"]*"', '', code)
    stripped = re.sub(r'\\.', '', stripped)
    return re.sub(r'\[[^\]]*\]', '', stripped)


def _is_date_code(code: str) -> bool:
    return bool(re.search(r'[ymdhs]', _format_code(code), re.IGNORECASE))


def _is_percent_code(code: str) -> bool:
    return '%' in _format_code(code)


def _xlsx_styles(archive: zipfile.ZipFile, budget: list[int]) -> tuple[set[int], set[int]]:
    """Возвращает индексы стилей ячеек с форматами даты и процентов."""
    try:
        root = _xml_root(archive, 'xl/styles.xml', budget)
    except KeyError:
        return set(), set()
    custom: dict[int, str] = {}
    for item in root.findall(f'{_sheet}numFmts/{_sheet}numFmt'):
        try:
            custom[int(item.get('numFmtId', ''))] = item.get('formatCode', '')
        except ValueError:
            continue
    built_in_dates = set(range(14, 23)) | {45, 46, 47}
    built_in_percent = {9, 10}
    dates: set[int] = set()
    percents: set[int] = set()
    formats = root.find(_sheet + 'cellXfs')
    if formats is not None:
        for index, item in enumerate(formats.findall(_sheet + 'xf')):
            try:
                fmt_id = int(item.get('numFmtId', '0'))
            except ValueError:
                fmt_id = 0
            code = custom.get(fmt_id, '')
            if fmt_id in built_in_dates or _is_date_code(code):
                dates.add(index)
            elif fmt_id in built_in_percent or _is_percent_code(code):
                percents.add(index)
    return dates, percents


def _excel_date(raw: str, date1904: bool) -> str | None:
    try:
        serial = float(raw)
    except ValueError:
        return None
    if not 0 <= serial < 2_958_466:
        return None
    base = datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30)
    if not date1904 and 0 < serial < 60:
        base = datetime(1899, 12, 31)
    try:
        moment = base + timedelta(days=serial)
    except OverflowError:
        return None
    if moment.microsecond >= 500_000:
        moment += timedelta(seconds=1)
    if serial < 1:
        return moment.strftime('%H:%M') if moment.second == 0 else moment.strftime('%H:%M:%S')
    if moment.hour == 0 and moment.minute == 0 and moment.second == 0:
        return moment.strftime('%Y-%m-%d')
    if moment.second == 0:
        return moment.strftime('%Y-%m-%d %H:%M')
    return moment.strftime('%Y-%m-%d %H:%M:%S')


def _percent(value: float) -> str:
    rendered = f'{value * 100:.2f}'.rstrip('0').rstrip('.')
    return ('0' if rendered in {'', '-0'} else rendered) + '%'


def _xlsx_cell(cell, shared: list[str], date_styles: set[int], percent_styles: set[int],
               date1904: bool, fallback: list[bool]) -> str:
    kind = cell.get('t')
    value = cell.find(_sheet + 'v')
    raw = (value.text or '') if value is not None else ''
    try:
        style = int(cell.get('s', ''))
    except ValueError:
        style = None
    if kind == 's':
        try:
            return shared[int(raw.strip())]
        except (ValueError, IndexError):
            return raw
    if kind == 'inlineStr':
        inline = cell.find(_sheet + 'is')
        return _xlsx_rich(inline) if inline is not None else ''
    if kind == 'b':
        return '1' if raw.strip() == '1' else '0'
    if raw != '':
        if style in date_styles and kind in (None, 'n'):
            converted = _excel_date(raw, date1904)
            if converted is not None:
                return converted
        elif style in percent_styles and kind in (None, 'n'):
            try:
                return _percent(float(raw))
            except ValueError:
                pass
        return raw
    formula = cell.find(_sheet + 'f')
    if formula is not None and formula.text:
        fallback[0] = True
    return ''


def _xlsx_position(ref: str) -> tuple[int, int]:
    match = re.fullmatch(r'([A-Za-z]+)(\d+)', ref.strip())
    if not match:
        raise ValueError(ref)
    column = 0
    for letter in match.group(1).upper():
        column = column * 26 + ord(letter) - 64
    return column, int(match.group(2))


def _xlsx_merges(root) -> list[tuple[int, int, int, int]]:
    """Возвращает объединённые диапазоны как (строка, колонка, последняя строка, последняя колонка)."""
    merges = []
    container = root.find(_sheet + 'mergeCells')
    if container is None:
        return merges
    for item in container.findall(_sheet + 'mergeCell'):
        if ':' not in (item.get('ref') or ''):
            continue
        start, end = item.get('ref').split(':', 1)
        try:
            min_col, min_row = _xlsx_position(start)
            max_col, max_row = _xlsx_position(end)
        except ValueError:
            continue
        merges.append((min_row, min_col, max_row, max_col))
    return merges


def _xlsx_sheet_rows(root, shared: list[str], date_styles: set[int], percent_styles: set[int],
                     date1904: bool, fallback: list[bool]) -> list[str]:
    if root.tag != _sheet + 'worksheet':
        raise ValueError('XLSX недоступен')
    data = root.find(_sheet + 'sheetData')
    if data is None:
        return []
    horizontal = [(min_row, min_col, max_col) for min_row, min_col, max_row, max_col in _xlsx_merges(root)
                  if min_row == max_row]
    rendered = []
    previous_row = 0
    for row in data.findall(_sheet + 'row'):
        try:
            row_number = int(row.get('r') or previous_row + 1)
        except ValueError:
            row_number = previous_row + 1
        previous_row = row_number
        cells: dict[int, str] = {}
        next_column = 1
        for cell in row.findall(_sheet + 'c'):
            match = re.match(r'([A-Za-z]+)', cell.get('r', ''))
            if match:
                column = 0
                for letter in match.group(1).upper():
                    column = column * 26 + ord(letter) - 64
            else:
                column = next_column
            next_column = column + 1
            text = _xlsx_cell(cell, shared, date_styles, percent_styles, date1904, fallback)
            text = text.replace('\r\n', ' ').replace('\n', ' ').replace('\r', ' ')
            if text.strip():
                cells[column] = text
        if cells:
            covered: set[int] = set()
            for min_row, min_col, max_col in horizontal:
                if min_row != row_number or min_col not in cells:
                    continue
                covered.update(column for column in range(min_col + 1, max_col + 1) if column not in cells)
            first, last = min(cells), max(cells)
            rendered.append(' | '.join(cells.get(column, '') for column in range(first, last + 1)
                                       if column not in covered))
    return rendered


def _xlsx(data: bytes, report: ImportReport) -> str:
    report.method = 'XLSX'
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            budget = [_ZIP_XML_LIMIT]
            names = archive.namelist()
            try:
                workbook = _xml_root(archive, 'xl/workbook.xml', budget)
            except KeyError as exc:
                raise ValueError('XLSX недоступен') from exc
            if workbook.tag != _sheet + 'workbook':
                raise ValueError('XLSX недоступен')
            properties = workbook.find(_sheet + 'workbookPr')
            date1904 = properties is not None and (properties.get('date1904') or '').lower() in {'1', 'true'}
            targets: dict[str, str] = {}
            try:
                rels = _xml_root(archive, 'xl/_rels/workbook.xml.rels', budget)
            except KeyError:
                rels = None
            if rels is not None:
                for rel in rels.findall(_package_rel + 'Relationship'):
                    rid, target = rel.get('Id'), rel.get('Target')
                    if rid and target and rel.get('TargetMode') != 'External':
                        targets[rid] = _part_target('xl', target)
            shared: list[str] = []
            if 'xl/sharedStrings.xml' in names:
                root = _xml_root(archive, 'xl/sharedStrings.xml', budget)
                if root.tag != _sheet + 'sst':
                    raise ValueError('XLSX недоступен')
                shared = [_xlsx_rich(item) for item in root.findall(_sheet + 'si')]
            date_styles, percent_styles = _xlsx_styles(archive, budget)
            sheets = workbook.findall(f'{_sheet}sheets/{_sheet}sheet')
            report.pages = len(sheets)
            parts: list[str] = []
            fallback = [False]
            available = set(names)
            for index, sheet in enumerate(sheets, 1):
                name = sheet.get('name') or f'Лист {index}'
                target = targets.get(sheet.get(_relationship + 'id')) or f'xl/worksheets/sheet{index}.xml'
                if target not in available:
                    report.warnings.append(f'Лист «{name}» — файл листа не найден.')
                    continue
                sheet_root = _xml_root(archive, target, budget)
                merged = len(_xlsx_merges(sheet_root))
                rows = _xlsx_sheet_rows(sheet_root, shared, date_styles, percent_styles, date1904, fallback)
                if rows:
                    parts.append(f'[Лист «{name}»]\n' + '\n'.join(rows))
                    report.extracted += 1
                    note = f' Объединённых ячеек: {merged}.' if merged else ''
                    report.warnings.append(f'Лист «{name}» — сверьте строки и ячейки с оригиналом.{note}')
            if fallback[0]:
                report.warnings.append('Формулы без сохранённого значения не рассчитаны — сверьте расчёты в оригинале.')
            if any(name.startswith('xl/media/') for name in names):
                report.warnings.append('В XLSX есть изображения — возможный текст внутри них не извлечён.')
            return '\n\n'.join(parts)
    except (zipfile.BadZipFile, KeyError, OSError) as exc:
        raise ValueError('XLSX недоступен') from exc


def _html(text: str, report: ImportReport) -> str:
    soup = BeautifulSoup(text, 'html.parser')
    embedded = _embedded_html(soup, report)
    for node in soup.find_all(['script', 'style', 'template', 'head']):
        node.decompose()
    if soup.find(['img', 'canvas', 'iframe']):
        report.warnings.append('Проверьте изображения и встроенные материалы в оригинале.')
    for number, table in enumerate(soup.find_all('table'), 1):
        if table.find_parent('table'):
            continue
        if table.select_one('[rowspan], [colspan], table'):
            report.warnings.append(f'Таблица {number} — проверьте сложную структуру ячеек.')
        rows = []
        for row in table.find_all('tr'):
            if row.find_parent('table') is table:
                rows.append(' | '.join(cell.get_text(' ', strip=True) for cell in
                                       row.find_all(['td', 'th'], recursive=False)))
        if rows:
            caption = table.caption.get_text(' ', strip=True) if table.caption else ''
            table.replace_with(f'Таблица {number} {caption}'.rstrip() + '\n' + '\n'.join(rows))
    return '\n\n'.join(filter(None, (soup.get_text('\n', strip=True), embedded)))


def _ocr(page: pymupdf.Page) -> str:
    folder = Path(os.environ.get('TESSDATA_PREFIX') or Path(sys.prefix) / 'tessdata')
    if not all((folder / f'{lang}.traineddata').is_file() for lang in ('rus', 'eng')):
        return ''
    if page.rect.get_area() * (200 / 72) ** 2 > 24_000_000:
        return ''
    layer = page.get_textpage_ocr(language='rus+eng', dpi=200, full=True, tessdata=str(folder))
    return page.get_text(textpage=layer, sort=True).strip()


def _readable_ocr(text: str) -> bool:
    """Reject symbol soup, without requiring a dictionary or a particular language."""
    visible = [char for char in text if not char.isspace()]
    words = re.findall(r'[^\W\d_]+', text, re.UNICODE)
    return bool(visible) and '\ufffd' not in text and (
        sum(char.isalnum() for char in visible) / len(visible) >= .65
        and sum(len(word) >= 3 for word in words) >= 2
    )


def _regions(items, gap: float, depth: int = 0):
    """Whitespace cuts: columns first, then horizontal bands around spanning titles.

    Items are (bbox, text). If geometry is ambiguous, keep separate lines;
    never invent a table or concatenate neighbouring columns into a sentence.
    """
    if len(items) < 2 or depth >= 40:
        return [items], False
    # Isolate a sparse heading band before looking for body columns. A centred
    # title need not cross every gutter, but still belongs before the columns.
    by_y = sorted(items, key=lambda item: item[0][1])
    top = by_y[0][0][1]
    edge = by_y[0][0][3]
    for index, item in enumerate(by_y[1:], 1):
        if edge - top > gap * 2:
            break
        if item[0][1] - edge >= gap / 2:
            above, above_columns = _regions(by_y[:index], gap, depth + 1)
            below, below_columns = _regions(by_y[index:], gap, depth + 1)
            return above + below, above_columns or below_columns
        edge = max(edge, item[0][3])
    for axis, minimum in ((0, gap), (1, gap / 3)):
        ordered = sorted(items, key=lambda item: item[0][axis])
        edge = ordered[0][0][axis + 2]
        cuts = []
        for index, item in enumerate(ordered[1:], 1):
            distance = item[0][axis] - edge
            if distance >= minimum:
                cuts.append((distance, index))
            edge = max(edge, item[0][axis + 2])
        if cuts:
            _, index = max(cuts)
            left, left_columns = _regions(ordered[:index], gap, depth + 1)
            right, right_columns = _regions(ordered[index:], gap, depth + 1)
            return left + right, axis == 0 or left_columns or right_columns
    return [sorted(items, key=lambda item: (item[0][1], item[0][0]))], False


def _pdf_layout(page: pymupdf.Page, report: ImportReport) -> str:
    label = f'Стр. {page.number + 1}'
    words = page.get_text('words')
    if not words:
        return ''
    gap = max(18, median(word[3] - word[1] for word in words) * 1.5)
    tables = []
    if page.get_drawings():
        try:
            tables = page.find_tables().tables
        except Exception:
            report.warnings.append(f'{label} — не удалось проверить структуру таблиц.')
    items = []
    remaining = list(words)
    for index, table in enumerate(tables, 1):
        rows = [' | '.join((cell or '').replace('\n', ' ') for cell in row) for row in table.extract()]
        rendered = '\n'.join(rows)
        box = pymupdf.Rect(table.bbox)
        contained = [word for word in remaining if pymupdf.Rect(word[:4]) in box]
        # Count occurrences too: a set comparison misses repeated values lost by a detector.
        source = Counter(re.findall(r'\w+', ' '.join(word[4] for word in contained), re.UNICODE))
        extracted = Counter(re.findall(r'\w+', rendered, re.UNICODE))
        if rendered.strip(' |\n') and not source - extracted:
            remaining = [word for word in remaining if not pymupdf.Rect(word[:4]) in box]
            items.append((tuple(box), f'[Таблица {index}, по строкам]\n{rendered}'))
        report.warnings.append(f'{label} — сверьте таблицу {index} с оригиналом.')
    lines = {}
    for word in remaining:
        lines.setdefault((word[5], word[6]), []).append(word)
    for line in lines.values():
        chunks = []
        for word in sorted(line, key=lambda word: word[0]):
            if not chunks or word[0] - chunks[-1][-1][2] >= gap:
                chunks.append([])
            chunks[-1].append(word)
        for chunk in chunks:
            box = (min(word[0] for word in chunk), min(word[1] for word in chunk),
                   max(word[2] for word in chunk), max(word[3] for word in chunk))
            items.append((box, ' '.join(word[4] for word in chunk)))
    regions, columns = _regions(items, gap)
    rendered = []
    for index, region in enumerate(regions, 1):
        content = '\n'.join(item[1] for item in region)
        if columns:
            x = min(item[0][0] for item in region)
            y = min(item[0][1] for item in region)
            content = f'[Блок {index}, x={x:.1f}, y={y:.1f}]\n{content}'
        rendered.append(content)
    if columns:
        report.warnings.append(f'{label} — текст разделён на блоки по координатам; сверьте порядок колонок и ячеек.')
    return '\n\n'.join(rendered)


def _pdf_links(page: pymupdf.Page) -> str:
    urls: list[str] = []
    try:
        links = page.get_links()
    except Exception:
        return ''
    for link in links:
        uri = link.get('uri')
        if uri and uri not in urls:
            urls.append(uri)
    return '\n'.join(f'[Ссылка] {url}' for url in urls)


def _has_words(text: str) -> bool:
    return bool(re.search(r'[^\W\d_]{2,}', text, re.UNICODE))


def _page(page: pymupdf.Page, report: ImportReport) -> str:
    label = f'Стр. {page.number + 1}'
    text = _pdf_layout(page, report)
    images = page.get_image_info()
    links = _pdf_links(page)

    def with_links(content: str) -> str:
        return '\n'.join(filter(None, (content, links if content else '')))

    # A short valid title over a photograph is not evidence of a broken text layer.
    if not text or '\ufffd' in text or (images and not _has_words(text)):
        try:
            scanned = _ocr(page)
        except RuntimeError:
            scanned = ''
        if _readable_ocr(scanned):
            report.method = 'PDF + OCR'
            report.warnings.append(f'{label} — сверьте распознанный текст и расположение ячеек.')
            content = scanned if not text else f'{text}\n[Распознавание страницы]\n{scanned}'
            return with_links(content)
        report.warnings.append(f'{label} — OCR не дал достоверного текста. Проверьте оригинал и языковые данные.')
    if images:
        report.warnings.append(f'{label} — проверьте содержимое изображений: возможный текст внутри них не извлечён отдельно.')
    return with_links(text)


def _pdf(data: bytes, report: ImportReport) -> str:
    parts = []
    length = 0
    with _pdf_lock, pymupdf.open(stream=data, filetype='pdf') as document:
        if document.needs_pass or not document.is_pdf:
            raise ValueError('PDF недоступен')
        report.pages = len(document)
        for index in range(report.pages):
            if index >= 500 or length >= _text_limit:
                report.warnings.append(f'Начиная со стр. {index + 1} документ не обработан. Разделите PDF.')
                break
            try:
                text = _page(document[index], report)
            except Exception:
                text = ''
                report.warnings.append(f'Стр. {index + 1} — ошибка извлечения.')
            if text:
                report.extracted += 1
                parts.append(f'[Страница {index + 1}]\n{text}')
                length += len(parts[-1])
    return '\n\n'.join(parts)


def extract_material(name: str, data: bytes, note: str = '') -> tuple[str, ImportReport]:
    suffix = Path(name).suffix.lower()
    report = ImportReport(method='Оригинал')
    text = ''
    try:
        if suffix == '.pdf':
            report.method = 'PDF'
            text = _pdf(data, report)
        elif suffix == '.docx':
            text = _docx(data, report)
        elif suffix == '.pptx':
            text = _pptx(data, report)
        elif suffix == '.xlsx':
            text = _xlsx(data, report)
        elif suffix in {'.html', '.htm', '.txt', '.md'}:
            report.method = 'HTML' if suffix in {'.html', '.htm'} else 'Текст'
            if len(data) > 8_000_000:
                raise ValueError('Слишком большой файл')
            try:
                decoded = data.decode('utf-8-sig')
            except UnicodeDecodeError:
                decoded = data.decode('cp1251')
                report.warnings.append('Выбрана кодировка Windows-1251. Проверьте кириллицу.')
            if '\x00' in decoded:
                raise ValueError('Неподдерживаемая кодировка')
            text = _html(decoded, report) if report.method == 'HTML' else decoded.strip()
        else:
            report.warnings.append('Для этого формата доступен только оригинал.')
    except Exception:
        report.warnings.append('Проверьте формат, размер и доступность файла.')
    if not text and not report.warnings:
        report.warnings.append('В файле не найден текст.')
    combined = '\n\n'.join(filter(None, (note, text)))
    if len(combined) > _text_limit:
        report.warnings.append('Текст обрезан до 2 млн знаков. Разделите документ.')
    return combined[:_text_limit], report
