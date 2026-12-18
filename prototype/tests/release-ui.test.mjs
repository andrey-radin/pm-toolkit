import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { FOCUSABLE, nextFocusIndex } from '../src/menu.ts';

const read = (path) => readFileSync(new URL(`../src/${path}`, import.meta.url), 'utf8');

function luminance(hex) {
  const channels = [1, 3, 5].map((index) => parseInt(hex.slice(index, index + 2), 16) / 255);
  const [r, g, b] = channels.map((value) =>
    value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(foreground, background) {
  const [light, dark] = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  return (light + 0.05) / (dark + 0.05);
}

test('Граница полей формы в тёмной теме не ниже 3:1', () => {
  const css = read('style.css');
  const block = css.match(/td input \{[^}]*\}/s)?.[0] ?? '';
  const border = block.match(/border: 1px solid (#[0-9a-f]{6})/i)?.[1];
  const background = block.match(/background: (#[0-9a-f]{6})/i)?.[1];
  assert.ok(border && background, 'У поля ввода должны быть явные цвета границы и фона');
  const ratio = contrast(border, background);
  assert.ok(ratio >= 3, `Контраст границы ${border} на ${background} = ${ratio.toFixed(2)}, нужно не ниже 3:1`);
});

test('Обход фокуса по кругу внутри открытого меню', () => {
  assert.equal(nextFocusIndex(3, 2, false), 0);
  assert.equal(nextFocusIndex(3, 0, true), 2);
  assert.equal(nextFocusIndex(3, 1, false), 2);
  assert.equal(nextFocusIndex(3, 1, true), 0);
  assert.equal(nextFocusIndex(0, -1, false), -1);
  assert.equal(nextFocusIndex(2, -1, true), 1);
});

test('Кнопка меню объявляет состояние и связь с панелью', () => {
  const source = read('main.tsx');
  assert.ok(FOCUSABLE.includes('button:not([disabled])'));
  assert.match(source, /aria-expanded=\{menu\}/);
  assert.match(source, /aria-controls="main-navigation"/);
  assert.match(source, /id="main-navigation"/);
  assert.match(source, /event\.key === 'Escape'/);
  assert.match(source, /menuButton\.current\?\.focus\(\)/);
});

test('Иерархия заголовков: h1 экрана есть на «Доске», боковая панель без заголовков', () => {
  const source = read('main.tsx');
  assert.match(source, /<h1>\{screenLabel\(screen\)\}<\/h1>/);
  assert.doesNotMatch(source, /screen !== 'Доска' && <h1>/);
  assert.doesNotMatch(source, /<h4/);
  const aside = source.slice(source.indexOf('<aside'), source.indexOf('</aside>'));
  assert.doesNotMatch(aside, /<h[1-6][\s>]/);
  assert.match(read('Discovery.tsx'), /<div className="laneHead">[\s\S]*?<h2>\{title\}<\/h2>/);
});
