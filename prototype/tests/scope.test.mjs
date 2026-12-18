import assert from 'node:assert/strict';
import test from 'node:test';
import { compareScope } from '../src/scope.ts';

const offer = { approvedAt: '2026-12-13', rows: [{ feature: 'Поиск' }, { feature: 'Фильтры' }] };
const project = {
  versions: [offer, { ...offer, approvedAt: undefined }, offer], scopeVersion: 1,
  scopeReviews: { 1: { 'FR-1': { text: 'Поиск', rows: [0], status: 'matched' } } },
  spec: '## Требования\nFR-2 Корзина\nFR-1 Поиск',
};

test('Сверка в обе стороны следует за номером и выбранной редакцией', () => {
  const result = compareScope(project);
  assert.deepEqual(result.missing.map(w => w.row.feature), ['Фильтры']);
  assert.equal(result.items[1].confirmed, true);
  assert.deepEqual(result.items[0].rows, []);
  assert.equal(compareScope({ ...project, scopeVersion: 2 }), null);
  assert.equal(compareScope({ ...project, scopeVersion: 3 }).missing.length, 2);
});

test('Изменение, удаление и повтор номера снимают подтверждение', () => {
  const changed = compareScope({ ...project, spec: 'FR-1 Поиск с фильтрами' });
  assert.equal(changed.items[0].saved.text, 'Поиск');
  assert.equal(changed.items[0].confirmed, false);
  assert.equal(changed.missing.length, 2);
  assert.deepEqual(compareScope({ ...project, spec: '' }).removed, ['FR-1']);
  const duplicate = compareScope({ ...project, spec: project.spec + '\nFR-1 Поиск\nНовая строка' });
  assert.equal(duplicate.items[1].invalid, true);
  assert.equal(duplicate.missing.length, 2);
  assert.deepEqual(duplicate.unnumbered, ['Новая строка']);
});
