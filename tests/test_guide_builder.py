"""Изолированные проверки A8/A9/C1. UNO не имитируется как реальная приёмка."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src' / 'pm_toolkit' / 'guide_builder'))
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from build import build_guide, ROOT
from release import W, digest, inspect_docx, receipt_path, write_receipt
from workspace import release_workspace

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9l8AAAAASUVORK5CYII=')


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.screens = self.root / 'screens'
        self.screens.mkdir()
        (self.screens / 'image.png').write_bytes(PNG)
        self.template = self.root / 'template.docx'
        document = Document()
        document.add_paragraph('Заказчик «Маяк»: утверждённый титул')
        document.add_paragraph('{{GUIDE_CONTENT}}')
        # Секция и её свойства после точки вставки должны пережить сборку.
        para = document.add_paragraph()
        section = OxmlElement('w:sectPr')
        size = OxmlElement('w:pgSz'); size.set(qn('w:w'), '15000')
        section.append(size)
        para._p.get_or_add_pPr().append(section)
        document.save(self.template)
        self.content = self.root / 'content.yaml'
        self.output = self.root / 'guide.docx'
        self.manifest = {'content': [{'h1': 'Раздел'}, {'body': 'Текст выпуска'},
                                    {'figure': {'file': 'image.png', 'caption': 'Экран'}},
                                    {'xref': [1]}]}
        self.save_manifest()

    def save_manifest(self):
        # JSON — подмножество YAML; для фикстуры достаточно stdlib.
        self.content.write_text(json.dumps(self.manifest, ensure_ascii=False), encoding='utf-8')

    def build(self, **options):
        return build_guide(self.content, self.template, self.screens, self.output,
                           update_fields=False, **options)

    def verify(self):
        return subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'verify.py'),
                               '--content', str(self.content), '--template', str(self.template),
                               '--screens', str(self.screens), '--output', str(self.output)],
                              capture_output=True, encoding='utf-8', errors='replace')

    def update_xml(self, mutate):
        with zipfile.ZipFile(self.output) as source:
            entries = {name: source.read(name) for name in source.namelist()}
        root = ET.fromstring(entries['word/document.xml'])
        mutate(root)
        entries['word/document.xml'] = ET.tostring(root, encoding='utf-8', xml_declaration=True)
        with zipfile.ZipFile(self.output, 'w') as target:
            for name, value in entries.items():
                target.writestr(name, value)
        receipt = json.loads(receipt_path(self.output).read_text(encoding='utf-8'))
        receipt.update(docx_sha256=digest(self.output), status='ready')
        write_receipt(self.output, receipt)

    def fill_test_toc(self):
        """Структурная фикстура заполненного TOC; это не тест Word/LibreOffice."""
        def mutate(root):
            for para in root.iter(W + 'p'):
                if not any(' TOC ' in (t.text or '') for t in para.iter(W + 'instrText')):
                    continue
                for text in para.iter(W + 't'):
                    text.text = '1 Раздел 3'
                link = ET.Element(W + 'hyperlink', {W + 'anchor': 'razd_1'})
                para.insert(len(para) - 1, link)
        self.update_xml(mutate)

    def test_missing_document_is_failure(self):
        self.assertEqual(self.verify().returncode, 1)

    def test_unupdated_toc_fails_despite_external_link(self):
        self.manifest['content'].append({'link': {'url': 'https://example.org', 'text': 'Сайт'}})
        self.save_manifest(); self.build()
        result = self.verify()
        self.assertEqual(result.returncode, 1)
        self.assertIn('оглавление', result.stdout)

    def test_control_then_yaml_and_image_change_are_rejected(self):
        self.build(); self.fill_test_toc()
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.manifest['content'][1]['body'] = 'Новая редакция'
        self.save_manifest()
        self.assertEqual(self.verify().returncode, 1)
        self.manifest['content'][1]['body'] = 'Текст выпуска'
        self.save_manifest()
        (self.screens / 'image.png').write_bytes(PNG + b'changed')
        self.assertEqual(self.verify().returncode, 1)

    def test_figure_29_and_sections_styles_title(self):
        self.manifest['content'] = [{'h1': 'Раздел'}] + [
            {'figure': {'file': 'image.png', 'caption': f'Экран {i}'}} for i in range(1, 30)] + [{'xref': [29]}]
        self.save_manifest(); self.build(); self.fill_test_toc()
        self.assertEqual(inspect_docx(self.output, self.manifest, self.screens), [])
        with zipfile.ZipFile(self.output) as release, zipfile.ZipFile(self.template) as template:
            root = ET.fromstring(release.read('word/document.xml'))
            text = ''.join(root.itertext())
            self.assertIn('Заказчик «Маяк»', text)
            self.assertNotIn('биоразнообразию', text)
            self.assertEqual(len(list(root.iter(W + 'sectPr'))), 2)
            self.assertEqual(release.read('word/styles.xml'), template.read('word/styles.xml'))
        self.assertEqual(self.verify().returncode, 0)

    def test_nested_figure_path_is_embedded_and_verified(self):
        diagrams = self.screens / 'diagrams'
        diagrams.mkdir()
        (diagrams / 'pm-toolkit-c4.png').write_bytes(PNG)
        self.manifest['content'] = [{'h1': 'Раздел'},
                                    {'figure': {'file': 'diagrams/pm-toolkit-c4.png',
                                                'caption': 'Схема контура'}},
                                    {'xref': [1]}]
        self.save_manifest(); self.build(); self.fill_test_toc()
        self.assertEqual(inspect_docx(self.output, self.manifest, self.screens), [])

    def test_wrong_ref_target_and_caption_target_rejected(self):
        self.manifest['content'].insert(3, {'figure': {'file': 'image.png', 'caption': 'Второй экран'}})
        self.save_manifest(); self.build(); self.fill_test_toc()
        def mutate(root):
            for node in root.iter(W + 'instrText'):
                if 'REF ris_1' in (node.text or ''):
                    node.text = node.text.replace('ris_1', 'ris_2')
        self.update_xml(mutate)
        self.assertEqual(self.verify().returncode, 1)
        self.build(); self.fill_test_toc()
        def swap(root):
            for node in root.iter(W + 'bookmarkStart'):
                name = node.get(W + 'name')
                if name in ('ris_1', 'ris_2'):
                    node.set(W + 'name', 'ris_2' if name == 'ris_1' else 'ris_1')
        self.update_xml(swap)
        self.assertEqual(self.verify().returncode, 1)

    def test_empty_toc_with_existing_links_is_rejected(self):
        self.build(); self.fill_test_toc()
        def empty(root):
            for para in root.iter(W + 'p'):
                if any(' TOC ' in (node.text or '') for node in para.iter(W + 'instrText')):
                    for node in para.iter(W + 't'):
                        node.text = ''
        self.update_xml(empty)
        self.assertEqual(self.verify().returncode, 1)

    def test_same_output_lock_is_respected(self):
        lock = Path(str(self.output) + '.lock')
        lock.write_text('another job')
        with self.assertRaises(FileExistsError):
            self.build()
        self.assertEqual(lock.read_text(), 'another job')

    def test_failed_build_preserves_previous_but_invalidates_release(self):
        self.build(); self.fill_test_toc()
        before = self.output.read_bytes()
        (self.screens / 'image.png').unlink()
        with self.assertRaises(FileNotFoundError):
            self.build()
        self.assertEqual(before, self.output.read_bytes())
        self.assertEqual(json.loads(receipt_path(self.output).read_text())['status'], 'failed')
        self.assertEqual(self.verify().returncode, 1)
        (self.screens / 'image.png').write_bytes(PNG)
        self.build()  # lock освобождён, повтор возможен

    def test_field_update_failure_does_not_publish_candidate(self):
        self.build()
        before = self.output.read_bytes()
        with self.assertRaises(RuntimeError):
            build_guide(self.content, self.template, self.screens, self.output,
                        lo_python=self.root / 'missing-python')
        self.assertEqual(before, self.output.read_bytes())
        self.assertEqual(self.verify().returncode, 1)

    def test_parallel_releases_are_isolated(self):
        other_content = self.root / 'other.yaml'
        other_content.write_text(json.dumps({'content': [{'h1': 'Клиент Б'}, {'body': 'Только Б'}]}), encoding='utf-8')
        other_output = self.root / 'other.docx'
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.build), pool.submit(build_guide, other_content,
                       self.template, self.screens, other_output, update_fields=False)]
            for future in futures:
                future.result()
        a = '\n'.join(p.text for p in Document(self.output).paragraphs)
        b = '\n'.join(p.text for p in Document(other_output).paragraphs)
        self.assertIn('Текст выпуска', a); self.assertNotIn('Только Б', a)
        self.assertIn('Только Б', b); self.assertNotIn('Текст выпуска', b)
        previous = other_output.read_bytes()
        (self.screens / 'image.png').unlink()
        with self.assertRaises(FileNotFoundError):
            self.build()
        self.assertEqual(previous, other_output.read_bytes())

    @unittest.skipUnless(Path('C:/Program Files/LibreOffice/program/python.exe').exists(),
                         'нужен Python с UNO из LibreOffice')
    def test_real_libreoffice_updates_fields(self):
        build_guide(self.content, self.template, self.screens, self.output,
                    lo_python='C:/Program Files/LibreOffice/program/python.exe')
        result = self.verify()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(Path('C:/Program Files/LibreOffice/program/python.exe').exists(),
                         'нужен LibreOffice')
    def test_workspace_neutral_release_pdf_and_immutable_directory(self):
        self.manifest = {'title': 'Руководство клиента Север',
                         'content': [{'h1': 'Начало работы'}, {'body': 'Только настоящий текст.'}]}
        self.save_manifest()
        destination = self.root / 'revision-1'
        result = release_workspace(self.content, destination)
        self.assertTrue((destination / 'guide.pdf').read_bytes().startswith(b'%PDF-'))
        text = '\n'.join(p.text for p in Document(result['docx']).paragraphs)
        self.assertIn(self.manifest['title'], text)
        self.assertEqual(inspect_docx(result['docx'], self.manifest, destination / 'screens'), [])
        self.assertEqual(result['sha256']['guide.docx'], digest(result['docx']))
        with self.assertRaises(FileExistsError):
            release_workspace(self.content, destination)

    @unittest.skipUnless(Path('C:/Program Files/LibreOffice/program/python.exe').exists(),
                         'нужен LibreOffice')
    def test_workspace_stages_nested_diagram(self):
        diagrams = self.screens / 'diagrams'
        diagrams.mkdir()
        (diagrams / 'pm-toolkit-c4.png').write_bytes(PNG)
        self.manifest['content'].insert(2, {'figure': {'file': 'diagrams/pm-toolkit-c4.png',
                                                      'caption': 'Схема контура'}})
        self.save_manifest()
        destination = self.root / 'revision-nested'
        result = release_workspace(self.content, destination, screens=self.screens)
        self.assertEqual(inspect_docx(result['docx'], self.manifest, destination / 'screens'), [])

    def test_workspace_missing_image_does_not_publish(self):
        destination = self.root / 'revision-2'
        with self.assertRaises(FileNotFoundError):
            release_workspace(self.content, destination, lo_python=sys.executable,
                              soffice='unused-before-missing-image')  # image.png не рядом с content
        self.assertFalse(destination.exists())

    @unittest.skipUnless(Path('C:/Program Files/LibreOffice/program/python.exe').exists(),
                         'нужен LibreOffice для регрессии длинного Windows-пути')
    def test_real_workspace_cli_deep_output_path(self):
        destination = (self.root / 'data' / 'guide-releases' / ('a' * 32)
                       / '.build-12345678' / 'output')
        while len(str(destination)) < 210:
            destination = destination / 'nested-release-data'
        result = subprocess.run(
            [sys.executable, '-X', 'utf8', str(ROOT / 'workspace.py'),
             '--content', str(self.content), '--screens', str(self.screens),
             '--output-dir', str(destination)],
            capture_output=True, encoding='utf-8', errors='replace', timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        published = json.loads(result.stdout)
        self.assertEqual(published['sha256']['guide.docx'], digest(destination / 'guide.docx'))
        self.assertEqual(published['sha256']['guide.pdf'], digest(destination / 'guide.pdf'))
        self.assertTrue((destination / 'guide.pdf').read_bytes().startswith(b'%PDF-'))
        verification = subprocess.run(
            [sys.executable, '-X', 'utf8', str(ROOT / 'verify.py'),
             '--content', str(destination / 'content.yaml'),
             '--template', str(destination / 'template.docx'),
             '--screens', str(destination / 'screens'),
             '--output', str(destination / 'guide.docx')],
            capture_output=True, encoding='utf-8', errors='replace', timeout=30)
        self.assertEqual(verification.returncode, 0, verification.stdout + verification.stderr)
        self.assertFalse(list(destination.parent.glob('.guide-release-*')))


if __name__ == '__main__':
    unittest.main()
