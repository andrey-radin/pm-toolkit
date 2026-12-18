# <anchor7 module="tests.test_coverage" layer="test" domain="research" classifiers="LAYER-TEST, DOMAIN-RESEARCH" summary="Проверяет примеры исследования, источники и переходы прототипа.">
#   <invariant id="INV-UX-SIMPLE-001" requirement="REQ-UX-SIMPLE-001" checks="EXP-UX-SIMPLE-001" accepts="PrototypeScenarios" proof="manual">EXP-UX-SIMPLE-001 проверить обзор, пять разделов, адаптивную смету и выдачу предложения в браузере</invariant>
#   <invariant id="INV-AUDIT-SOURCES-001" requirement="REQ-SOURCES-001" checks="EXP-SOURCES-001" accepts="ResearchCoverage" proof="manual">EXP-SOURCES-001 в репозитории три каталога инструментов без подмодулей, smoke сверяет дерево HEAD</invariant>
#   <invariant id="INV-ARCH-OPTIONS-001" requirement="REQ-ARCH-001" checks="EXP-ARCH-001" accepts="ResearchCoverage" proof="manual">EXP-ARCH-001 рецензент сверяет варианты архитектуры с решениями в индексе ADR</invariant>
#   <invariant id="INV-UX-INTRO-001" requirement="REQ-UX-001" checks="EXP-INTRO-001" accepts="PrototypeScenarios" proof="manual">EXP-INTRO-001 из письма открывается первая смета и отдельный сценарий поддержки</invariant>
#   <invariant id="INV-UX-SUPPORT-001" requirement="REQ-UX-001" checks="EXP-UX-001" accepts="PrototypeScenarios" proof="manual">EXP-UX-001 в примере поддержки проверяются пересчёт часов и остановка обновления снимка</invariant>
#   <invariant id="INV-VIEWS-001" requirement="REQ-VIEWS-001" checks="EXP-VIEWS-001" accepts="PrototypeScenarios" proof="manual">EXP-VIEWS-001 из трёх представлений открывается общая смета выбранного проекта</invariant>
#   <invariant id="INV-WORKSPACE-001" requirement="REQ-WORKSPACE-001" checks="EXP-WORKSPACE-001" accepts="PrototypeScenarios" proof="manual">EXP-WORKSPACE-001 на доске проверяются этапы, версии сметы и выборочная съёмка</invariant>
#   <invariant id="INV-OFFER-UI-001" requirement="REQ-OFFER-001" checks="EXP-OFFER-UI-001" accepts="PrototypeScenarios" proof="manual">EXP-OFFER-UI-001 проверить перестановку, сверку ответов и скачанные XLSX и КП по сценарию этапа 2</invariant>
#   <invariant id="INV-RESERVE-UI-001" requirement="REQ-OFFER-001" checks="EXP-RESERVE-001" accepts="PrototypeScenarios" proof="manual">EXP-RESERVE-001 сверить первую сдачу и две итерации с бюджетом роли, постановкой, XLSX и КП</invariant>
#   <invariant id="INV-OFFER-VAT-001" requirement="REQ-OFFER-VAT-001" checks="EXP-OFFER-VAT-001" accepts="PrototypeScenarios" proof="manual">EXP-OFFER-VAT-001 в браузере сверить ставки 5, 20 и 0%, перезагрузку и выгрузки XLSX и КП</invariant>
#   <invariant id="INV-SPEC-QUESTIONS-001" requirement="REQ-SPEC-QUESTIONS-001" checks="EXP-SPEC-QUESTIONS-001" accepts="PrototypeScenarios" proof="manual">EXP-SPEC-QUESTIONS-001 сверить номера раздела 29 с открытыми вопросами, проверить вставку и экспорт</invariant>
#   <invariant id="INV-SCOPE-001" requirement="REQ-SCOPE-001" checks="EXP-SCOPE-001" accepts="PrototypeScenarios" proof="manual">EXP-SCOPE-001 проверить пропуски в обе стороны, смену редакции, повторную сверку и сохранение решений</invariant>
#   <invariant id="INV-C3-001" requirement="REQ-C3-001" checks="EXP-C3-001" accepts="ResearchCoverage" proof="manual">EXP-C3-001 опись парного опыта различает совпадение содержимого и расположение входов P3X</invariant>
#   <invariant id="INV-A7-001" requirement="REQ-A7-001" checks="EXP-A7-001" accepts="ResearchCoverage" proof="manual">EXP-A7-001 сверить десять фрагментов с протоколом и контекстом сохранённого заключения</invariant>
# </anchor7>
"""Проверка полноты перехода от исследования к плану работ."""

import hashlib
import json
import re
import tomllib
import unittest
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / 'docs'


class ResearchCoverage(unittest.TestCase):
    def test_c3_paired_inventory(self):
        examples = DOCS / 'examples'
        records = json.loads((examples / 'c3-files.json').read_text(encoding='utf-8'))
        panels = {'legacy': {}, 'web': {}}
        for record in records:
            files = panels[record['panel']]
            self.assertNotIn(record['path'], files)
            self.assertRegex(record['sha256'], r'^[0-9a-f]{64}$')
            files[record['path']] = record['sha256']
        for panel, files in panels.items():
            for pdf in (examples / 'proposals.pdf', examples / 'review/review.pdf'):
                self.assertEqual(files[f'raw/{pdf.name}'], hashlib.sha256(pdf.read_bytes()).hexdigest())
            self.assertEqual(len(files), 10)
        for name in ('proposals.md', 'review.md'):
            path = f'normalized/{name}'
            self.assertEqual(panels['legacy'][path], panels['web'][path])
        for port in range(18321, 18324):
            for suffix in ('snapshot.md', 'urls.txt'):
                name = f'127.0.0.1_{port}-{suffix}'
                legacy = f'normalized/competitors/http-127-0-0-1-{port}/{name}'
                self.assertEqual(panels['legacy'][legacy], panels['web'][f'normalized/{name}'])

    def test_a7_review_sample(self):
        sample = DOCS / 'examples/a7'
        cases = json.loads((sample / 'cases.json').read_text(encoding='utf-8'))
        protocol = (sample / 'README.md').read_text(encoding='utf-8')
        rows = re.findall(r'^\| ((?:N?FR|G|H)-\d+),', protocol, re.M)
        self.assertCountEqual(rows, [case['id'] for case in cases])
        self.assertEqual(len(set(rows)), 10)
        for issue in (True, False):
            self.assertEqual(sum(case['issue'] is issue for case in cases), 5)
        for case in cases:
            self.assertTrue(case['check'].strip())

    def test_single_product_tree(self):
        with (DOCS.parent / 'anchor/smoke.toml').open('rb') as plan:
            step = next(s for s in tomllib.load(plan)['step'] if s['name'] == 'single-product-tree')
        self.assertEqual(step['expect_log'], ['single-product-tree'])
        self.assertFalse((DOCS.parent / 'tools').exists())
        self.assertTrue((DOCS.parent / 'src/pm_toolkit/guide_builder/workspace.py').is_file())
        self.assertFalse((DOCS.parent / '.gitmodules').exists())


class PrototypeScenarios(unittest.TestCase):
    """Проверяем переходы между примерами до ручной проверки сценариев в браузере."""

    def test_example_navigation(self):
        intro = (DOCS / 'prototype.html').read_text(encoding='utf-8')
        support = (DOCS / 'support-example.html').read_text(encoding='utf-8')
        self.assertIn('href="support-example.html"', intro)
        self.assertIn('href="prototype.html"', support)
        self.assertIn('href="../prototype/dist/index.html"', intro)
        self.assertTrue((DOCS.parent / 'prototype/index.html').is_file())
