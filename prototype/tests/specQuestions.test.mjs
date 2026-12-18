import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { checkQuestions } from '../src/specQuestions.ts';

test('В разделе 29 пилота пропущен только Q-23', () => {
  const root = new URL('./fixtures/example/', import.meta.url);
  const read = path => readFileSync(new URL(path, root), 'utf8');
  const spec = read('spec.md');
  const questions = read('questions.yaml').split(/^- id: Q-/m).slice(1).map((block, i) => {
    assert.equal(parseInt(block), i + 1);
    return { text: block.match(/^  question: (.+)/m)[1], closed: !/^  status: открыт$/m.test(block) };
  });
  const result = checkQuestions({ questions, spec });
  assert.equal(result.total, 9);
  assert.deepEqual(result.missing, [22]);
  const updated = result.insert(22);
  assert.deepEqual(checkQuestions({ questions, spec: updated }).missing, []);
  assert.equal(updated.replace(/\n\n- Q-23\. .* — Открыт/, ''), spec);
});

test('Ссылки вне раздела и похожие номера не засчитываются', () => {
  const questions = [{ text: 'Кто согласует?' }, { text: 'Срок?', closed: true }];
  const spec = '## Решения и вопросы\nQ-10. Другое\n\n## Итог\nQ-1. См. повестку';
  const result = checkQuestions({ questions, spec });
  assert.deepEqual(result.missing, [0]);
  const updated = result.insert(0);
  assert.ok(updated.endsWith('## Итог\nQ-1. См. повестку'));
  assert.equal(checkQuestions({ questions, spec: updated }).insert(0), updated);
});

test('В старом черновике одна запись покрывает один вопрос', () => {
  const questions = [{ text: 'Срок?' }, { text: 'Срок?' }];
  const spec = '## Решения и вопросы\nСрок? — Открыт';
  assert.deepEqual(checkQuestions({ questions, spec }).missing, [1]);
});
