import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { acceptancePlan, addCriterion } from '../src/acceptance.ts';
import { readClauses } from '../src/scope.ts';

const appendix = readFileSync(new URL('./fixtures/example/acceptance-appendix.md', import.meta.url), 'utf8');
const first = appendix.split('### FR-021')[0];

test('Приложение В: 24 точных основания, без придуманных условий', () => {
  const { rows, requirements, unmatched } = acceptancePlan(readClauses(''), first, []);
  assert.equal(requirements, 20);
  assert.deepEqual(unmatched, []);
  assert.equal(new Set(rows.map(r => r.key)).size, 24);
  assert.deepEqual(rows.map(r => r.initial.criterion), first.split(/\r?\n/).filter(l => l.startsWith('- ')).map(l => l.slice(2)));
  const file = rows.find(r => r.id === 'FR-014').initial;
  assert.match(file.action, />10 МБ/);
  assert.match(file.expected, /Файл слишком большой/);
  assert.equal(rows.find(r => r.id === 'FR-020').initial.action, '');
  assert.equal(rows.filter(r => r.current).length, 0);
});

test('FR-036 оставляет оба варианта и уточнение', () => {
  const row = acceptancePlan(readClauses(''), appendix, []).rows.find(r => r.id === 'FR-036');
  assert.equal(row.initial.status, 'clarify');
  assert.match(row.initial.expected, /принимать отклики.*ссылку на карьерный портал/);
  assert.match(row.initial.evidence, /Уточнить/);
});

test('Смена требования или критерия, дубль и удаление исключают старый зачёт', () => {
  const spec = 'FR-1 Поиск\nFR-2 Карта';
  const text = '### FR-1 Поиск\n- Видны страницы';
  const [first, second] = acceptancePlan(readClauses(spec), text, []).rows;
  assert.equal(second.gap, 'Нет критерия');
  const saved = { ...first.initial, status: 'passed', given: 'Страница', action: 'Найти', evidence: 'Найдена' };
  const plan = (s, t) => acceptancePlan(readClauses(s), t, [saved]);
  assert.equal(plan(spec, text).rows[0].current.status, 'passed');
  assert.equal(plan(spec + '!', text).rows[0].current.status, 'passed');
  for (const changed of [plan(spec.replace('Поиск','Каталог'), text), plan(spec, text + '!'),
    plan(spec, text + '\n' + text), plan('FR-2 Карта', text), plan(spec, '')]) {
    assert(!changed.rows.some(r => r.current));
  }
  assert.deepEqual(plan('', '').removed, [saved]);
});

test('Новый критерий дописывается в существующий раздел без повторного заголовка', () => {
  const text = '### FR-1 Поиск\n- Видны страницы\n\n### FR-2 Карта\n- Есть разделы\n';
  const added = addCriterion(text, 'FR-1', 'Работает пустая выдача');
  assert.equal(added.match(/### FR-1/g).length, 1);
  assert.deepEqual(added.split('\n').slice(0, 4), ['### FR-1 Поиск', '- Видны страницы', '- Работает пустая выдача', '']);
  const fresh = addCriterion('', 'FR-3', 'Открывается форма');
  assert.equal(fresh, '### FR-3\n- Открывается форма\n');
  assert.equal(addCriterion(text, 'FR-9', 'Новый раздел'), text.trimEnd() + '\n\n### FR-9\n- Новый раздел\n');
  assert.equal(addCriterion('### FR-1 Поиск\r\n- Видны страницы\r\n', 'FR-1', 'Ещё'), '### FR-1 Поиск\r\n- Видны страницы\r\n- Ещё\r\n');
  const duplicate = '### FR-1 A\n- x\n### FR-1 B\n- y\n';
  assert.equal(addCriterion(duplicate, 'FR-1', 'z'), duplicate);
  assert.equal(addCriterion('   ', 'FR-2', 'z'), '### FR-2\n- z\n');
});
