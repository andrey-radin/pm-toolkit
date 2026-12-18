# <anchor7 module="scripts.b6.pilot" layer="test" domain="research" classifiers="LAYER-TEST, DOMAIN-RESEARCH" summary="Проверяет выпуск и сохранность комплекта B6.">
#   <invariant id="INV-B6-PILOT-001" requirement="REQ-COMPOSE-001" checks="EXP-B6-PILOT-001" accepts="checked, make_guide, check_documents, open_estimate, estimate, prepare, verify, main" proof="manual">EXP-B6-PILOT-001 сверяет ТЗ, историю, оглавление, смету и четыре вложения после переноса</invariant>
# </anchor7>
"""Два прохода B6 на локальном учебном сервере до и после пересоздания."""

import argparse
import io
import json
import os
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from openpyxl import load_workbook
from playwright.sync_api import APIResponse, Page, expect, sync_playwright
from pypdf import PdfReader

HEADINGS = ('Основание оценки', 'Проверка результата')
FILES = ('estimate.xlsx', 'screen.png', 'guide.docx', 'guide.pdf')


def checked(response: APIResponse) -> APIResponse:
    if not response.ok:
        raise RuntimeError(f'{response.url} HTTP {response.status}: {response.text()[:300]}')
    return response


def make_guide(folder: Path, name: str) -> None:
    doc = Document()
    doc.add_paragraph(name)
    doc.add_paragraph('Содержание')
    toc = doc.add_paragraph()
    for kind in ('begin', 'separate', 'end'):
        field = OxmlElement('w:fldChar')
        field.set(qn('w:fldCharType'), kind)
        toc.add_run()._r.append(field)
        if kind == 'begin':
            instruction = OxmlElement('w:instrText')
            instruction.text = r' TOC \o "1-1" \h '
            toc.add_run()._r.append(instruction)
        elif kind == 'separate':
            toc.add_run('Обновить оглавление')
    doc.add_page_break()
    doc.add_heading(HEADINGS[0], 1)
    doc.add_paragraph('Выберите письмо «Бриф» и добавьте в смету поиск по каталогу.')
    doc.add_heading(HEADINGS[1], 1)
    doc.add_paragraph('Проверьте итог с управлением за 25 часов. Сумма без НДС равна 37 500 ₽.')
    doc.add_picture(str(folder / 'screen.png'), width=Inches(6))
    doc.save(folder / 'draft.docx')
    subprocess.run([
        os.environ.get('UNO_PYTHON', '/usr/bin/python3'), Path(__file__).with_name('export.py'), folder,
    ], check=True, timeout=90)


def check_documents(folder: Path) -> None:
    with ZipFile(folder / 'guide.docx') as archive:
        xml = ElementTree.fromstring(archive.read('word/document.xml'))
        # Вложенные поля ссылок могут содержать собственные разделители.
        depth = 0
        toc_depth = None
        entries = []
        for node in xml.iter():
            if node.tag == qn('w:fldChar'):
                kind = node.get(qn('w:fldCharType'))
                if kind == 'begin':
                    depth += 1
                elif kind == 'end':
                    if toc_depth == depth:
                        break
                    depth -= 1
            elif node.tag == qn('w:instrText') and (node.text or '').strip().startswith('TOC '):
                toc_depth = depth
            elif node.tag == qn('w:t') and toc_depth is not None:
                entries.append(node.text or '')
        if ''.join(entries).replace(' ', '') != ''.join(title + '2' for title in HEADINGS).replace(' ', ''):
            raise ValueError('В DOCX ожидаются две строки оглавления со страницей 2')
    pages = PdfReader(folder / 'guide.pdf').pages
    if len(pages) != 2 or any(title not in page.extract_text() for page in pages for title in HEADINGS):
        raise ValueError('Проверьте оглавление и разделы на страницах 1 и 2 PDF')


def open_estimate(page: Page, name: str) -> None:
    page.goto('/')
    page.locator('.project').filter(has_text=name).click()
    page.locator('.menu').filter(has_text='Смета').click()


def estimate(page: Page) -> bytes:
    expect(page.get_by_label('Функция 1', exact=True)).to_have_value('Поиск')
    expect(page.get_by_label('Источник 1', exact=True).locator('option:checked')).to_have_text('Бриф')
    page.get_by_text('Состав и предложение', exact=True).click()
    with page.expect_download() as download:
        page.get_by_role('button', name='Скачать XLSX', exact=True).click()
    data = download.value.path().read_bytes()
    sheet = load_workbook(io.BytesIO(data), data_only=True).active
    if (sheet['G3'].value, sheet['E5'].value, sheet['F5'].value) != ('Бриф', 25, 37500):
        raise ValueError('В XLSX изменился источник, сумма или число часов')
    return data


def prepare(page: Page, folder: Path) -> dict:
    name = f'B6-{uuid4().hex[:10]}'
    state = {'name': name, 'req': ['Поиск'], 'sources': [{'kind': 'Письмо', 'title': 'Бриф', 'text': 'Поиск'}]}
    project = checked(page.request.post('/api/projects', multipart={'state': json.dumps(state)})).json()
    url = f"/api/projects/{project['id']}"
    open_estimate(page, name)
    page.get_by_label('Основание для новых работ', exact=True).select_option(label='Бриф')
    page.get_by_text('Добавить текст в смету', exact=True).click()
    for field, value in [('Страница 1', 'Каталог'), ('Разработка 1', '20'), ('Управление, %', '25')]:
        page.get_by_label(field, exact=True).fill(value)
    page.get_by_text('Собрать смету', exact=True).click()
    expect(page.get_by_text('Все изменения сохранены')).to_be_visible()
    page.screenshot(path=folder / 'screen.png')
    (folder / 'estimate.xlsx').write_bytes(estimate(page))
    page.locator('.menu').filter(has_text='ТЗ').click()
    editor = page.get_by_label('ТЗ', exact=True)
    page.get_by_text('Собрать черновик ТЗ', exact=True).click()
    expect(editor).to_have_value(f'# {name}\n\n## Структура\nКаталог\n\n## Требования\nFR-1 Поиск\n\n## Решения и вопросы\n')
    expect(page.get_by_text('Все изменения сохранены')).to_be_visible()
    draft = checked(page.request.get(url)).json()
    if draft['spec'] != editor.input_value():
        raise ValueError('Черновик ТЗ не сохранён')
    spec = draft['spec'].replace('FR-1 Поиск', 'FR-1 Поиск по названию товара')
    editor.fill(spec)
    expect(page.get_by_text('Все изменения сохранены')).to_be_visible()
    make_guide(folder, name)
    check_documents(folder)
    project = checked(page.request.get(url)).json()
    if project['spec'] != spec or project['revision'] <= draft['revision']:
        raise ValueError('Уточнение ТЗ не сохранено отдельной редакцией')
    revisions = [draft['revision'], project['revision']]
    if len(project['versions']) != 1:
        raise ValueError('Редакция сметы не сохранена')
    hashes = {}
    for filename in FILES:
        data = (folder / filename).read_bytes()
        response = checked(page.request.post(url + '/sources', multipart={
            'expected_revision': str(project['revision']), 'kind': 'Документ', 'title': filename,
            'file': {'name': filename, 'mimeType': 'application/octet-stream', 'buffer': data},
        }))
        project = response.json()
        hashes[filename] = sha256(data).hexdigest()
    history = checked(page.request.get(url + '/history')).json()
    if not set(revisions).issubset(item['revision'] for item in history):
        raise ValueError('В истории отсутствует редакция ТЗ')
    return {'id': project['id'], 'name': name, 'revision': project['revision'], 'hashes': hashes,
            'spec': spec, 'specRevisions': revisions, 'history': history}


def verify(page: Page, record: dict) -> None:
    url = f"/api/projects/{record['id']}"
    project = checked(page.request.get(url)).json()
    for key in ('id', 'name', 'revision', 'spec'):
        if project[key] != record[key]:
            raise ValueError(f'Изменилось поле {key}')
    if checked(page.request.get(url + '/history')).json() != record['history']:
        raise ValueError('Изменилась история редакций проекта')
    attachments = {s['title']: s['fileId'] for s in project['sources'] if s.get('fileId')}
    for filename in FILES:
        data = checked(page.request.get(f'{url}/files/{attachments[filename]}')).body()
        if sha256(data).hexdigest() != record['hashes'][filename]:
            raise ValueError(f'Изменился файл {filename}')
    open_estimate(page, project['name'])
    estimate(page)
    page.locator('.menu').filter(has_text='ТЗ').click()
    expect(page.get_by_label('ТЗ', exact=True)).to_have_value(record['spec'])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['prepare', 'verify'])
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--record', type=Path, default=Path('/results/project.json'))
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'))
        page = browser.new_page(base_url=f'http://127.0.0.1:{args.port}', viewport={'width': 1440, 'height': 900})
        checked(page.request.get('/api/health'))
        if args.action == 'prepare':
            with tempfile.TemporaryDirectory() as tmp:
                record = prepare(page, Path(tmp))
            args.record.write_text(json.dumps(record), encoding='utf8')
        else:
            record = json.loads(args.record.read_text(encoding='utf8'))
            verify(page, record)
        browser.close()
        print(args.action, record['name'], record['id'], record['revision'], record['specRevisions'], record['hashes'])


if __name__ == '__main__':
    main()
