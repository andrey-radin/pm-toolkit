"""Regression cases for H35: layout, tables and conservative OCR."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf

from pm_toolkit.materials import extract_material


class PdfLayoutTests(unittest.TestCase):
    def pdf(self, entries, *, table=False):
        with pymupdf.open() as doc:
            page = doc.new_page(width=600, height=400)
            if table:
                for x in (30, 200, 370):
                    page.draw_line((x, 80), (x, 200))
                for y in (80, 120, 160, 200):
                    page.draw_line((30, y), (370, y))
            for x, y, text in entries:
                page.insert_text((x, y), text)
            return doc.tobytes()

    def test_columns_read_down_before_across_with_spanning_title(self):
        # Intentionally interleaved source order; the title crosses the gutter.
        data = self.pdf([(40, 40, 'A long title spanning the left and right columns of this report'),
                         (40, 100, 'Company Alpha'), (320, 100, 'Company Beta'),
                         (40, 120, 'Alpha service 12500'), (320, 120, 'Beta service 43000'),
                         (40, 140, 'Alpha last'), (320, 140, 'Beta last')])
        text, report = extract_material('columns.pdf', data)
        self.assertLess(text.index('Alpha last'), text.index('Company Beta'))
        self.assertLess(text.index('this report'), text.index('Company Alpha'))
        self.assertIn('x=', text)
        self.assertTrue(any('колонок' in warning for warning in report.warnings))
        for line in text.splitlines():
            self.assertFalse('Alpha' in line and 'Beta' in line)
        self.assertEqual(text.count('12500'), 1)

    def test_table_stays_between_before_and_after_without_duplicate_values(self):
        data = self.pdf([(40, 50, 'Before table'), (40, 105, 'Work'), (210, 105, 'Cost'),
                         (40, 145, 'Catalog'), (210, 145, '12500'),
                         (40, 185, 'Support'), (210, 185, '12500'), (40, 240, 'After table')], table=True)
        text, report = extract_material('table.pdf', data)
        self.assertIn('Work | Cost\nCatalog | 12500\nSupport | 12500', text)
        self.assertEqual(text.count('12500'), 2)
        self.assertLess(text.index('Before table'), text.index('Work | Cost'))
        self.assertLess(text.index('Support | 12500'), text.index('After table'))
        self.assertEqual(report.extracted, 1)

    def test_three_columns_follow_centered_heading(self):
        data = self.pdf([(240, 40, 'Lab projects'),
                         (40, 100, 'Alpha'), (230, 100, 'Beta'), (430, 100, 'Gamma'),
                         (40, 120, 'Alpha end'), (230, 120, 'Beta end'), (430, 120, 'Gamma end')])
        text, _ = extract_material('three.pdf', data)
        self.assertLess(text.index('Lab projects'), text.index('Alpha'))
        self.assertLess(text.index('Alpha end'), text.index('Beta'))
        self.assertLess(text.index('Beta end'), text.index('Gamma'))

    def test_empty_table_cell_keeps_column_position(self):
        data = self.pdf([(40, 105, 'Work'), (210, 105, 'Cost'),
                         (40, 145, 'Catalog'), (40, 185, 'Support'), (210, 185, '12500')], table=True)
        text, _ = extract_material('empty-cell.pdf', data)
        self.assertIn('Work | Cost\nCatalog | \nSupport | 12500', text)

    def test_detector_losing_repeated_value_preserves_original_words(self):
        data = self.pdf([(40, 100, '12500'), (210, 100, '12500')], table=True)
        table = SimpleNamespace(bbox=(30, 80, 370, 200), extract=lambda: [['12500', '']])
        with patch.object(pymupdf.Page, 'find_tables', return_value=SimpleNamespace(tables=[table])):
            text, _ = extract_material('table.pdf', data)
        self.assertEqual(text.count('12500'), 2)
        self.assertNotIn('по строкам', text)

    def test_short_valid_text_over_image_does_not_trigger_ocr(self):
        data = self.pdf([(40, 100, 'Institute report')])
        with patch.object(pymupdf.Page, 'get_image_info', return_value=[{'bbox': (0, 0, 600, 400)}]), \
                patch('pm_toolkit.materials._ocr', return_value='M = ie " Nor) <') as ocr:
            text, report = extract_material('cover.pdf', data)
        ocr.assert_not_called()
        self.assertIn('Institute report', text)
        self.assertNotIn('Nor)', text)
        self.assertEqual(report.method, 'PDF')
        self.assertTrue(any('возможный текст' in warning for warning in report.warnings))

    def test_empty_scan_rejects_noise_and_accepts_readable_text(self):
        data = self.pdf([])
        for recognized, extracted in [('M = ie " Nor) <', 0), ('Срок 15.12.2026 Сумма 12500 руб.', 1)]:
            with self.subTest(recognized=recognized), patch('pm_toolkit.materials._ocr', return_value=recognized):
                text, report = extract_material('scan.pdf', data)
            self.assertEqual(report.extracted, extracted)
            if extracted:
                self.assertIn(recognized, text)
                self.assertEqual(report.method, 'PDF + OCR')
            else:
                self.assertEqual(text, '')
                self.assertEqual(report.method, 'PDF')
            self.assertTrue(any('Стр. 1' in warning for warning in report.warnings))

    def test_small_images_are_explicitly_flagged_even_with_dense_text(self):
        data = self.pdf([(40, 100, 'Software portfolio: ' + 'native text ' * 6)])
        with patch.object(pymupdf.Page, 'get_image_info', return_value=[{'bbox': (0, 0, 10, 10)}]):
            _, report = extract_material('logos.pdf', data)
        self.assertTrue(any('возможный текст' in warning for warning in report.warnings))
