# <anchor7 module="pm_toolkit.guide_builder.workspace" layer="application" domain="workspace" classifiers="LAYER-APPLICATION, DOMAIN-WORKSPACE" summary="????????? ??????????? ??? ????????? ?????? DOCX ? PDF ? ????????? ???????? ???????.">
#   <invariant id="INV-GUIDE-BUILDER-WORKSPACE-001" requirement="REQ-CLOSEOUT-001" checks="EXP-CLOSEOUT-001" accepts="libreoffice_paths,neutral_template,release_workspace,main" proof="manual">EXP-CLOSEOUT-001 ?????? ???????? ??????????? ????? ??? ?????????? ???????, ????????? ???? ???????? ? ????????? ???????? ?????? ???????.</invariant>
# </anchor7>
"""Изолированный выпуск guide.docx и guide.pdf для приложения."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import yaml
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from build import build_guide
from release import digest
from lo_runtime import export_pdf


def libreoffice_paths(lo_python=None, soffice=None):
    lo_python = lo_python or os.environ.get('PM_TOOLKIT_LO_PYTHON')
    windows_program = Path(os.environ.get('PROGRAMFILES', 'C:/Program Files')) / 'LibreOffice/program'
    if not lo_python and (windows_program / 'python.exe').exists():
        lo_python = str(windows_program / 'python.exe')
    lo_python = lo_python or sys.executable
    bundled = Path(lo_python).parent / ('soffice.exe' if os.name == 'nt' else 'soffice')
    soffice = soffice or os.environ.get('PM_TOOLKIT_SOFFICE') or (
        str(bundled) if bundled.exists() else shutil.which('soffice') or shutil.which('libreoffice'))
    if not soffice:
        raise RuntimeError('не найден LibreOffice; задайте PM_TOOLKIT_SOFFICE и PM_TOOLKIT_LO_PYTHON')
    return lo_python, soffice


def neutral_template(path, title):
    document = Document()
    document.add_paragraph(title)
    document.add_paragraph('СОДЕРЖАНИЕ')
    marker = document.add_paragraph('{{GUIDE_CONTENT}}')
    # TOC вставляется перед меткой; основной текст — после разрыва секции.
    section = OxmlElement('w:sectPr')
    section_type = OxmlElement('w:type'); section_type.set(qn('w:val'), 'nextPage')
    section.append(section_type)
    marker._p.get_or_add_pPr().append(section)
    document.save(path)


def release_workspace(content, output_dir, template=None, *, screens=None,
                      lo_python=None, soffice=None):
    """Возвращает пути/sha256. output_dir обязан отсутствовать; публикуется целиком.

    По умолчанию figure.file разрешается относительно каталога content.
    Никакие изображения не генерируются. Нужен хотя бы один h1/h2/h3 для TOC.
    """
    content, output_dir = Path(content).resolve(), Path(output_dir).resolve()
    if output_dir.exists():
        raise FileExistsError('каталог выпуска уже существует: ' + str(output_dir))
    manifest = yaml.safe_load(content.read_text(encoding='utf-8'))
    configured_template = template or os.environ.get('PM_TOOLKIT_GUIDE_TEMPLATE')
    lo_python, soffice = libreoffice_paths(lo_python, soffice)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.guide-release-', dir=output_dir.parent) as temporary:
        stage = Path(temporary) / 'release'
        stage.mkdir()
        # Фиксируем использованные входы, чтобы verify можно было повторить позднее.
        snapshot = stage / 'content.yaml'
        shutil.copyfile(content, snapshot)
        staged_template = stage / 'template.docx'
        if configured_template:
            shutil.copyfile(configured_template, staged_template)
        else:
            neutral_template(staged_template, manifest.get('title') or 'Руководство пользователя')
        staged_screens = stage / 'screens'
        staged_screens.mkdir()
        source_screens = Path(screens).resolve() if screens else content.parent
        for item in manifest['content']:
            if 'figure' in item:
                filename = item['figure']['file']
                relative = Path(filename)
                if relative.is_absolute() or '..' in relative.parts:
                    raise ValueError('figure.file должен быть относительным путём внутри screens')
                destination = staged_screens / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_screens / relative, destination)
        docx = build_guide(snapshot, staged_template, staged_screens, stage / 'guide.docx',
                           lo_python=lo_python, soffice=soffice)
        pdf = stage / 'guide.pdf'
        export_pdf(docx, pdf, soffice)
        hashes = {name: digest(stage / name) for name in ('guide.docx', 'guide.pdf')}
        (stage / 'release.json').write_text(json.dumps({'sha256': hashes}, indent=2), encoding='utf-8')
        stage.rename(output_dir)
    return {'output_dir': str(output_dir), 'docx': str(output_dir / 'guide.docx'),
            'pdf': str(output_dir / 'guide.pdf'), 'sha256': hashes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--content', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--template')
    parser.add_argument('--screens')
    parser.add_argument('--lo-python')
    parser.add_argument('--soffice')
    args = parser.parse_args()
    try:
        result = release_workspace(**vars(args))
    except Exception as exc:
        print('ОШИБКА:', exc, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
