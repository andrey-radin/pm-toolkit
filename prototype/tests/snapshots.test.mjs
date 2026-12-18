import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { detectPages, fragmentError, linesOf, pageMaterials } from '../src/snapshots.ts';

test('Выгрузка сайта сохраняет 29 отдельных страниц и границы разделов', () => {
  const path = './fixtures/example/site-snapshot.md';
  const text = readFileSync(new URL(path, import.meta.url), 'utf8');
  const lines = linesOf(text);
  const pages = detectPages(lines);
  assert.equal(pages.length, 29);
  assert.equal(fragmentError(lines, pages), '');
  const materials = pageMaterials([{pages, text, path, kind: 'Конкурент', digest:'abc', captured:'2026-12-14'}]);
  assert.doesNotMatch(materials[0].text, /## ОБОРУДОВАНИЕ/);
  assert.match(materials[1].text, /^## ОБОРУДОВАНИЕ/);
  for (const [i, item] of materials.entries()) {
    assert.deepEqual(item.text.match(/^URL: .+$/gm), [`URL: ${pages[i].url}`]);
  }
});

test('Заголовок и адрес без содержимого не образуют снимок', () => {
  const lines = linesOf('## Страница\r\nURL: https://example.org/\r\n');
  assert.match(fragmentError(lines, detectPages(lines)), /Пустой/);
});
