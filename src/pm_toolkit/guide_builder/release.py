# <anchor7 module="pm_toolkit.guide_builder.release" layer="application" domain="workspace" classifiers="LAYER-APPLICATION, DOMAIN-WORKSPACE" summary="????????? ??????????? ????? ? ?????????? DOCX, ??????????, ???????? ? ?????? ?? ???????.">
#   <invariant id="INV-GUIDE-BUILDER-RELEASE-001" requirement="REQ-CLOSEOUT-001" checks="EXP-CLOSEOUT-001" accepts="same_image,digest,source_digest,receipt_path,write_receipt,fields,inspect_docx" proof="manual">EXP-CLOSEOUT-001 ???????? ????????? ?????? ??????????, ???????????? ???? ? ????? ???? ????????.</invariant>
#   <invariant id="INV-GUIDE-FIGURES-001" requirement="REQ-GUIDE-FIGURES-001" checks="EXP-GUIDE-FIGURES-001" accepts="same_image,source_digest,inspect_docx" proof="manual">EXP-GUIDE-FIGURES-001 вложенный рисунок из screens сверяется с встроенным изображением, нумерацией и подписью; изменение исходника во время сборки отклоняет выпуск.</invariant>
# </anchor7>
"""Общие проверки выпуска. Только стандартная библиотека; без запуска CLI при импорте."""
import hashlib
import io
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'


def same_image(embedded, source):
    if embedded == source:
        return True
    # LibreOffice может перекодировать PNG без изменения пикселей.
    from PIL import Image
    with Image.open(io.BytesIO(embedded)) as left, Image.open(io.BytesIO(source)) as right:
        return left.size == right.size and left.convert('RGBA').tobytes() == right.convert('RGBA').tobytes()


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_digest(content, screens, template, manifest):
    files = [('content', Path(content)), ('template', Path(template))]
    files += [(f'figure:{i}', Path(screens) / item['figure']['file'])
              for i, item in enumerate(manifest['content']) if 'figure' in item]
    return hashlib.sha256(json.dumps([(name, digest(path)) for name, path in files],
                                     ensure_ascii=False).encode('utf-8')).hexdigest()


def receipt_path(output):
    return Path(str(output) + '.build.json')


def write_receipt(output, data):
    target = receipt_path(output)
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(target)


def fields(root):
    """Читает составные поля, включая вложенные REF/PAGEREF внутри TOC."""
    stack, result = [], []
    for node in root.iter():
        if node.tag == W + 'fldSimple':
            result.append({'instruction': node.get(W + 'instr', ''),
                           'text': ''.join(node.itertext()),
                           'anchors': [n.get(W + 'anchor') for n in node.iter(W + 'hyperlink')]})
        elif node.tag == W + 'fldChar':
            kind = node.get(W + 'fldCharType')
            if kind == 'begin':
                stack.append({'instruction': '', 'text': '', 'anchors': [], 'separated': False})
            elif kind == 'separate' and stack:
                stack[-1]['separated'] = True
            elif kind == 'end' and stack:
                result.append(stack.pop())
        elif node.tag == W + 'instrText' and stack:
            stack[-1]['instruction'] += node.text or ''
        elif node.tag == W + 't':
            for field in stack:
                if field['separated']:
                    field['text'] += node.text or ''
        elif node.tag == W + 'hyperlink':
            for field in stack:
                if field['separated'] and node.get(W + 'anchor'):
                    field['anchors'].append(node.get(W + 'anchor'))
    return result


def inspect_docx(output, manifest, screens):
    errors = []
    with zipfile.ZipFile(output) as archive:
        root = ET.fromstring(archive.read('word/document.xml'))
        relationships = {n.get('Id'): n.get('Target') for n in
                         ET.fromstring(archive.read('word/_rels/document.xml.rels'))}
        bookmarks = {}
        for para in root.iter(W + 'p'):
            for bookmark in para.iter(W + 'bookmarkStart'):
                bookmarks.setdefault(bookmark.get(W + 'name'), []).append(para)
        all_fields = fields(root)
        for field in all_fields:
            match = re.match(r'\s*(?:REF|PAGEREF)\s+(\S+)', field['instruction'])
            if match and len(bookmarks.get(match[1], [])) != 1:
                errors.append('битая или неоднозначная цель поля: ' + match[1])
        for link in root.iter(W + 'hyperlink'):
            anchor = link.get(W + 'anchor')
            if anchor and anchor not in bookmarks:
                errors.append('битая внутренняя ссылка: ' + anchor)
        toc = [f for f in all_fields if re.match(r'\s*TOC\b', f['instruction'])]
        if not toc or not all(f['text'].strip() and f['anchors'] and
                              'Содержание будет сформировано' not in f['text'] for f in toc):
            errors.append('оглавление отсутствует, пусто или не обновлено')
        figures = [item['figure'] for item in manifest['content'] if 'figure' in item]
        seq = [f for f in all_fields if re.match(r'\s*SEQ\b', f['instruction'])]
        if len(seq) != len(figures):
            errors.append('число SEQ не совпадает с числом рисунков')
        paragraphs = list(root.iter(W + 'p'))
        for i, figure in enumerate(figures, 1):
            targets = bookmarks.get(f'ris_{i}', [])
            if len(targets) != 1:
                errors.append(f'нет единственной закладки ris_{i}')
                continue
            para = targets[0]
            numbered = [f for f in fields(para) if re.match(r'\s*SEQ\b', f['instruction'])]
            text = ''.join(t.text or '' for t in para.iter(W + 't'))
            if len(numbered) != 1 or numbered[0]['text'].strip() != str(i) or figure['caption'] not in text:
                errors.append(f'неверная подпись/SEQ цели ris_{i}')
            index = paragraphs.index(para)
            previous = paragraphs[index - 1] if index else ET.Element('empty')
            images = list(previous.iter(A + 'blip'))
            try:
                target = relationships[images[0].get(R + 'embed')]
                name = target.lstrip('/') if target.startswith('/') else 'word/' + target
                if not same_image(archive.read(name), (Path(screens) / figure['file']).read_bytes()):
                    errors.append(f'неверное изображение цели ris_{i}')
            except (KeyError, IndexError):
                errors.append(f'нет изображения перед ris_{i}')
        actual_refs = []
        for field in all_fields:
            match = re.match(r'\s*REF\s+ris_(\d+)\b', field['instruction'])
            if match:
                actual_refs.append(int(match[1]))
                if field['text'].strip() != match[1]:
                    errors.append('неверный номер REF ris_' + match[1])
        expected_refs = [n for item in manifest['content'] for n in item.get('xref', [])]
        if actual_refs != expected_refs:
            errors.append('цели ссылок на рисунки не соответствуют YAML')
    return errors
