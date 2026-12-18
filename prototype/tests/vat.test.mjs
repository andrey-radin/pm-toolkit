import assert from 'node:assert/strict';
import test from 'node:test';
import { vatAmounts, vatRate } from '../src/vat.ts';

test('НДС 5%: сумма без НДС сохраняется, с НДС растёт в 1,05 раза', () => {
  const five = vatAmounts(18000, 5);
  assert.deepEqual(five, { net: 18000, vat: 900, gross: 18900 });
  assert.ok(Math.abs(five.gross - five.net * 1.05) < 0.005);
});

test('Изменённая ставка, копейки и нулевая сумма', () => {
  assert.deepEqual(vatAmounts(18000, 20), { net: 18000, vat: 3600, gross: 21600 });
  assert.deepEqual(vatAmounts(1234.56, 5), { net: 1234.56, vat: 61.73, gross: 1296.29 });
  assert.deepEqual(vatAmounts(0, 20), { net: 0, vat: 0, gross: 0 });
});

test('Ставка по умолчанию 5% и границы 0–100', () => {
  assert.equal(vatRate(undefined), 5);
  assert.equal(vatRate(''), 5);
  assert.equal(vatRate(-5), 0);
  assert.equal(vatRate(150), 100);
});
