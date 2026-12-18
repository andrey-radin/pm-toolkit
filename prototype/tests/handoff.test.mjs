import assert from 'node:assert/strict';
import test from 'node:test';
import { readClauses } from '../src/scope.ts';
import { evidenceRecords, projectReport } from '../src/handoff.ts';

const choice = { selected: 0, clause: 'FR-1', wording: 'Почта', answer: 'SMTP', basis: 'п. 3', recorded: '14 декабря' };
const project = {
  name: 'Заявки', spec: 'FR-1 Почта\nFR-10 Вложения', repo: 'forms', base: 'old', head: 'new',
  sources: [{ id: 's1', title: 'Протокол', kind: 'Встреча', text: 'Лишние сведения' }],
  questions: [{ text: 'Канал?', answer: 'SMTP' }],
  decisions: [{ question: 0, recommended: 1, options: ['SMTP', 'API'], history: [choice] }],
};
function render(p) {
  const source = readClauses(p.spec);
  return projectReport(p, source, evidenceRecords(p, source));
}

test('Без кода и материала выгружается описание требований с пробелами', () => {
  const text = render(project);
  assert.match(text, /Описание требований · реализация требует проверки/);
  assert.match(text, /материал решения не привязан/);
  assert.match(text, /Рекомендация команды — B · API/);
  assert.match(text, /Выбор клиента — A · SMTP/);
  assert.doesNotMatch(text.split('## FR-10')[1], /DEC-001/);
});

test('Выгружается последний выбор, изменённый ответ и старый код требуют сверки', () => {
  const last = { ...choice, sourceId: 's1', basis: 'п. 5', answer: 'API', selected: 1 };
  const text = render({ ...project, decisions: [{ ...project.decisions[0], history: [choice, last] }],
    codeEvidence: [{ claim: 'Отправка', requirement: 'FR-1', wording: 'Почта', repo: 'forms', ref: 'old',
      finding: 'supports', excerpt: 'send()', path: 'mail.ts', start: 4, end: 4, digest: 'abc', note: 'Только код' }] });
  assert.match(text, /Протокол» · s1/);
  assert.match(text, /изменился ответ/);
  assert.match(text, /Описание требований · реализация требует проверки/);
  assert.doesNotMatch(text, /п. 3|Лишние сведения/);
});
