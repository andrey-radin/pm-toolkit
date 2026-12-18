import assert from 'node:assert/strict';
import test from 'node:test';
import { taskTotals } from '../src/tracker.ts';

test('Факт по двум задачам и неизвестный остаток', () => {
  const tasks = [{actual: 60.1, remaining: 0}, {actual: 39.9, remaining: null}];
  assert.deepEqual(taskTotals(80, tasks), {actual: 100, delta: 20, percent: 25, forecast: null});
  tasks[1] = {actual: 19.9, remaining: 2.5};
  assert.deepEqual(taskTotals(80, tasks), {actual: 80, delta: 0, percent: 0, forecast: 82.5});
});

test('Нулевые часы отличаются от отсутствующего факта', () => {
  assert.equal(taskTotals(80, [{actual: 0, remaining: 0}]).forecast, 0);
  assert.equal(taskTotals(80, [{actual: 1, remaining: 0}, {actual: null, remaining: 0}]).delta, null);
  assert.equal(taskTotals(0, [{actual: 3, remaining: 0}]).percent, null);
});
