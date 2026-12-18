"""Regression cases for H37: DOCX extras, PDF links and cautious OCR."""

import io
import unittest
import zipfile
from unittest.mock import patch

import pymupdf

from pm_toolkit.materials import extract_material

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
OFFICE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


def archive(entries: dict[str, str | bytes]) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as book:
        for name, value in entries.items():
            book.writestr(name, value.encode('utf-8') if isinstance(value, str) else value)
    return stream.getvalue()


def docx(body: str = '', extras: dict[str, str] | None = None, rels: str = '') -> bytes:
    entries = {
        'word/document.xml': f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>',
    }
    if rels:
        entries['word/_rels/document.xml.rels'] = f'<Relationships xmlns="{REL}">{rels}</Relationships>'
    entries.update(extras or {})
    return archive(entries)


def paragraph(text: str) -> str:
    return f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p>'


def pdf(entries, *, link: str | None = None) -> bytes:
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=400)
        for x, y, text in entries:
            page.insert_text((x, y), text)
        if link:
            page.insert_link({'kind': pymupdf.LINK_URI, 'from': pymupdf.Rect(40, 90, 320, 110), 'uri': link})
        return doc.tobytes()


class DocxExtraTests(unittest.TestCase):
    def test_nested_table_gets_its_own_number_and_warning(self):
        nested = (f'<w:tbl><w:tr><w:tc>{paragraph("Внутри A")}</w:tc>'
                  f'<w:tc>{paragraph("Внутри B")}</w:tc></w:tr></w:tbl>')
        data = docx(f'<w:tbl><w:tr><w:tc>{paragraph("Внешняя")}{nested}</w:tc></w:tr></w:tbl>')
        text, report = extract_material('nested.docx', data)
        self.assertIn('[Таблица 1]', text)
        self.assertIn('Внешняя [Вложенная таблица 2] Внутри A | Внутри B', text)
        self.assertTrue(any('Вложенная таблица 2' in warning for warning in report.warnings))
        self.assertTrue(any('Таблица 1' in warning for warning in report.warnings))

    def test_header_and_footer_are_read_once(self):
        rels = (f'<Relationship Id="rId1" Type="{OFFICE}/header" Target="header1.xml"/>'
                f'<Relationship Id="rId2" Type="{OFFICE}/header" Target="header1.xml"/>'
                f'<Relationship Id="rId3" Type="{OFFICE}/footer" Target="footer1.xml"/>')
        extras = {
            'word/header1.xml': f'<w:hdr xmlns:w="{W}">{paragraph("Договор 42")}</w:hdr>',
            'word/footer1.xml': f'<w:ftr xmlns:w="{W}">{paragraph("Лист 1")}</w:ftr>',
        }
        text, report = extract_material('header.docx', docx(paragraph('Текст'), extras, rels))
        self.assertIn('[Колонтитул] Договор 42', text)
        self.assertIn('[Нижний колонтитул] Лист 1', text)
        self.assertEqual(text.count('Договор 42'), 1)
        self.assertEqual(report.method, 'DOCX')

    def test_footnotes_skip_separators_and_comments_keep_author(self):
        extras = {
            'word/footnotes.xml': (
                f'<w:footnotes xmlns:w="{W}">'
                f'<w:footnote w:type="separator" w:id="-1">{paragraph("Разделитель")}</w:footnote>'
                f'<w:footnote w:id="1">{paragraph("Примечание к договору")}</w:footnote>'
                f'</w:footnotes>'
            ),
            'word/comments.xml': (
                f'<w:comments xmlns:w="{W}">'
                f'<w:comment w:id="0" w:author="Анна">{paragraph("Уточнить срок")}</w:comment>'
                f'</w:comments>'
            ),
        }
        text, _ = extract_material('notes.docx', docx(paragraph('Текст'), extras))
        self.assertIn('[Сноска 1] Примечание к договору', text)
        self.assertIn('[Комментарий 0, автор: Анна] Уточнить срок', text)
        self.assertNotIn('Разделитель', text)

    def test_unreadable_header_warns_and_keeps_body(self):
        rels = f'<Relationship Id="rId1" Type="{OFFICE}/header" Target="header1.xml"/>'
        extras = {'word/header1.xml': f'<!DOCTYPE x><w:hdr xmlns:w="{W}"/>'}
        text, report = extract_material('broken-header.docx', docx(paragraph('Основной текст'), extras, rels))
        self.assertIn('Основной текст', text)
        self.assertTrue(any('Колонтитул DOCX не прочитан' in warning for warning in report.warnings))


class PdfExtraTests(unittest.TestCase):
    def test_page_links_are_kept_with_text(self):
        text, report = extract_material('links.pdf', pdf([(40, 100, 'Client site')], link='https://example.com'))
        self.assertIn('Client site', text)
        self.assertIn('[Ссылка] https://example.com', text)
        self.assertEqual(report.extracted, 1)

    def test_ocr_runs_for_image_page_without_words(self):
        data = pdf([(40, 100, '12500 43000')])
        with patch.object(pymupdf.Page, 'get_image_info', return_value=[{'bbox': (0, 0, 600, 400)}]), \
                patch('pm_toolkit.materials._ocr', return_value='Счёт 12500 руб.') as ocr:
            text, report = extract_material('scan.pdf', data)
        ocr.assert_called_once()
        self.assertIn('[Распознавание страницы]\nСчёт 12500 руб.', text)
        self.assertEqual(report.method, 'PDF + OCR')

    def test_ocr_stays_off_for_readable_title_over_image(self):
        data = pdf([(40, 100, 'Institute report')])
        with patch.object(pymupdf.Page, 'get_image_info', return_value=[{'bbox': (0, 0, 600, 400)}]), \
                patch('pm_toolkit.materials._ocr', return_value='M = ie " Nor) <') as ocr:
            text, _ = extract_material('cover.pdf', data)
        ocr.assert_not_called()
        self.assertIn('Institute report', text)
