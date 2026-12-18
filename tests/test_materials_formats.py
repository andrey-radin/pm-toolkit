"""Regression cases for H36: native PPTX and XLSX extraction."""

import io
import zipfile
import unittest
from unittest.mock import patch

from pm_toolkit.materials import extract_material

P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
S = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'


def archive(entries: dict[str, str | bytes]) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as book:
        for name, value in entries.items():
            book.writestr(name, value.encode('utf-8') if isinstance(value, str) else value)
    return stream.getvalue()


def pptx_entries() -> dict[str, str | bytes]:
    def slide(body: str) -> str:
        return (f'<?xml version="1.0" encoding="UTF-8"?>'
                f'<p:sld xmlns:p="{P}" xmlns:a="{A}"><p:cSld><p:spTree>{body}</p:spTree></p:cSld></p:sld>')

    def shape(text: str) -> str:
        return (f'<p:sp><p:txBody><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>')

    def cell(text: str) -> str:
        return f'<a:tc><a:txBody><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></a:txBody></a:tc>'

    table = (f'<p:graphicFrame><a:graphic><a:graphicData><a:tbl>'
             f'<a:tr>{cell("Роль")}{cell("Часы")}</a:tr>'
             f'<a:tr>{cell("Аналитик")}{cell("12")}</a:tr>'
             f'</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')
    return {
        'ppt/presentation.xml': (
            f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst>'
            f'<p:sldId id="256" r:id="rId2"/><p:sldId id="257" r:id="rId1"/>'
            f'</p:sldIdLst></p:presentation>'
        ),
        'ppt/_rels/presentation.xml.rels': (
            f'<Relationships xmlns="{PKG}">'
            f'<Relationship Id="rId1" Type="slide" Target="slides/slide1.xml"/>'
            f'<Relationship Id="rId2" Type="slide" Target="slides/slide2.xml"/>'
            f'</Relationships>'
        ),
        'ppt/slides/slide1.xml': slide(shape('Первый слайд')),
        'ppt/slides/slide2.xml': slide(shape('Смета') + table),
        'ppt/media/image1.png': b'png',
    }


def xlsx_entries() -> dict[str, str | bytes]:
    workbook = (
        f'<workbook xmlns="{S}" xmlns:r="{R}"><workbookPr date1904="0"/><sheets>'
        f'<sheet name="Итоги" sheetId="1" r:id="rId2"/>'
        f'<sheet name="Детали" sheetId="2" r:id="rId1"/>'
        f'</sheets></workbook>'
    )
    rels = (
        f'<Relationships xmlns="{PKG}">'
        f'<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/>'
        f'<Relationship Id="rId2" Type="worksheet" Target="worksheets/sheet2.xml"/>'
        f'</Relationships>'
    )
    shared = (
        f'<sst xmlns="{S}"><si><t>Роль</t></si><si><t>Часы</t></si>'
        f'<si><r><t>Ана</t></r><r><t>литик</t></r></si></sst>'
    )
    styles = (
        f'<styleSheet xmlns="{S}">'
        f'<numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts>'
        f'<cellXfs count="4"><xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="14"/><xf numFmtId="9"/></cellXfs>'
        f'</styleSheet>'
    )
    totals = (
        f'<worksheet xmlns="{S}"><sheetData>'
        f'<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
        f'<row r="2"><c r="A2" t="s"><v>2</v></c><c r="C2"><v>12</v></c></row>'
        f'<row r="3"><c r="A3" t="inlineStr"><is><t>Разработчик</t></is></c>'
        f'<c r="B3"><f>SUM(C2:C2)</f><v>12</v></c></row>'
        f'<row r="4"><c r="A4" s="2"><v>46023</v></c><c r="B4" s="1"><v>46023</v></c></row>'
        f'<row r="5"><c r="A5" t="inlineStr"><is><t>Объединили</t></is></c>'
        f'<c r="C5"><v>7</v></c><c r="D5" s="3"><v>0.25</v></c></row>'
        f'</sheetData><mergeCells count="1"><mergeCell ref="A5:B5"/></mergeCells></worksheet>'
    )
    details = (
        f'<worksheet xmlns="{S}"><sheetData>'
        f'<row r="1"><c r="B1" t="inlineStr"><is><t>Значение</t></is></c></row>'
        f'<row r="2"><c r="A2"><v>5</v></c><c r="C2"><v>7</v></c></row>'
        f'<row r="3"><c r="A3" t="inlineStr"><is><t>Итог</t></is></c>'
        f'<c r="B3"><f>1+1</f></c></row>'
        f'</sheetData></worksheet>'
    )
    return {
        'xl/workbook.xml': workbook,
        'xl/_rels/workbook.xml.rels': rels,
        'xl/sharedStrings.xml': shared,
        'xl/styles.xml': styles,
        'xl/worksheets/sheet1.xml': details,
        'xl/worksheets/sheet2.xml': totals,
    }


class PptxExtractionTests(unittest.TestCase):
    def test_slides_follow_presentation_order_and_extract_tables(self):
        text, report = extract_material('pilot.pptx', archive(pptx_entries()))
        self.assertLess(text.index('Смета'), text.index('Первый слайд'))
        self.assertIn('[Слайд 1]\nСмета', text)
        self.assertIn('[Таблица 1]\nРоль | Часы\nАналитик | 12', text)
        self.assertIn('[Слайд 2]\nПервый слайд', text)
        self.assertEqual(report.method, 'PPTX')
        self.assertEqual((report.pages, report.extracted), (2, 2))
        self.assertTrue(any('Слайд 1' in warning and 'таблицу 1' in warning for warning in report.warnings))
        self.assertTrue(any('изображения' in warning for warning in report.warnings))

    def test_pptx_rejects_broken_archive_doctype_entity_and_oversize(self):
        with self.subTest(case='broken'):
            text, report = extract_material('bad.pptx', b'not a zip', 'Письмо')
            self.assertEqual(text, 'Письмо')
            self.assertTrue(any('Проверьте формат' in warning for warning in report.warnings))
        for case in ('doctype', 'entity'):
            entries = pptx_entries()
            payload = f'<!{case.upper()} x ["y"]><p:sld xmlns:p="{P}"/>'
            entries['ppt/slides/slide1.xml'] = payload
            with self.subTest(case=case):
                text, report = extract_material('bad.pptx', archive(entries))
                self.assertEqual(text, '')
                self.assertTrue(any('Проверьте формат' in warning for warning in report.warnings))
        with patch('pm_toolkit.materials._ZIP_XML_LIMIT', 64):
            text, report = extract_material('big.pptx', archive(pptx_entries()))
        self.assertEqual(text, '')
        self.assertTrue(any('Проверьте формат' in warning for warning in report.warnings))


class XlsxExtractionTests(unittest.TestCase):
    def test_sheets_follow_workbook_order_strings_dates_and_empty_cells(self):
        text, report = extract_material('estimate.xlsx', archive(xlsx_entries()))
        self.assertLess(text.index('[Лист «Итоги»]'), text.index('[Лист «Детали»]'))
        self.assertIn(
            '[Лист «Итоги»]\nРоль | Часы\nАналитик |  | 12\nРазработчик | 12\n2026-01-01 | 2026-01-01\n'
            'Объединили | 7 | 25%',
            text,
        )
        self.assertIn('[Лист «Детали»]\nЗначение\n5 |  | 7\nИтог', text)
        self.assertEqual(report.method, 'XLSX')
        self.assertEqual((report.pages, report.extracted), (2, 2))
        self.assertTrue(any('Формулы без сохранённого значения' in warning for warning in report.warnings))
        self.assertEqual(sum('сверьте строки и ячейки' in warning for warning in report.warnings), 2)

    def test_xlsx_rejects_broken_archive_doctype_entity_and_oversize(self):
        with self.subTest(case='broken'):
            text, report = extract_material('bad.xlsx', b'not a zip', 'Письмо')
            self.assertEqual(text, 'Письмо')
            self.assertTrue(any('Проверьте формат' in warning for warning in report.warnings))
        for case in ('doctype', 'entity'):
            entries = xlsx_entries()
            entries['xl/workbook.xml'] = f'<!{case.upper()} x ["y"]><workbook xmlns="{S}"/>'
            with self.subTest(case=case):
                text, report = extract_material('bad.xlsx', archive(entries))
                self.assertEqual(text, '')
                self.assertTrue(any('Проверьте формат' in warning for warning in report.warnings))
        with patch('pm_toolkit.materials._ZIP_XML_LIMIT', 64):
            text, report = extract_material('big.xlsx', archive(xlsx_entries()))
        self.assertEqual(text, '')
        self.assertTrue(any('Проверьте формат' in warning for warning in report.warnings))
