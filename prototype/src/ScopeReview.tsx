import { useState } from 'react';
import { Button, Checkbox, Group, NativeSelect, Stack, TextInput } from '@mantine/core';
import { calculate, rub, sum } from './offer';
import type { Props, Row } from './project';
import { compareScope, type ScopeDecision } from './scope';

const labels = {
  pending: 'Уточнить основание', matched: 'Соответствует смете',
  changed: 'Объём изменился', outside: 'Вне сметы',
};
const workLabel = (row: Row, i: number) =>
  `№ ${i + 1} · ${[row.page, row.feature].filter(Boolean).join(' — ')} · ${sum(row)} ч`;

export function ScopeReview({ p, change, go, compact }: Props & { compact?: boolean }) {
  const approvals = p.versions.flatMap((v, i) => v.approvedAt ? [{ value: String(i + 1),
    label: `№ ${i + 1} · ${rub(v.amount)} · ${new Date(v.approvedAt).toLocaleDateString('ru-RU')}` }] : []);
  const result = compareScope(p);
  return <section className="scope">
    <h3>Сверка ТЗ со сметой</h3>
    {!approvals.length ? <Group>
      <span>В проекте пока нет согласованной редакции.</span>
      <Button variant="default" onClick={() => go('Смета')}>Открыть смету</Button>
    </Group> : <Stack gap="sm">
      {!compact && <NativeSelect label="Согласованная редакция" value={result ? String(p.scopeVersion) : '0'}
        data={[{ value: '0', label: 'Выберите редакцию для сверки' }, ...approvals]}
        onChange={e => change({ scopeVersion: Number(e.target.value) })} />}
      {result && <Comparison key={`${p.id}:${p.scopeVersion}`} p={p} change={change} result={result} compact={compact} />}
      {compact && <Group><Button variant="light" onClick={() => go('ТЗ')}>Сверить со сметой</Button></Group>}
    </Stack>}
  </section>;
}

type ComparisonProps = Pick<Props, 'p' | 'change'> & {
  result: NonNullable<ReturnType<typeof compareScope>>;
  compact?: boolean;
};

function Comparison({ p, change, result, compact }: ComparisonProps) {
  const { items, missing, works, offer, reviews, removed, unnumbered } = result;
  const [selected, select] = useState(items[0]?.id ?? '');
  const current = items.find(item => item.id === selected) ?? items[0];
  const amount = calculate(p).amount;
  const delta = Math.round((amount - offer.amount) * 100) / 100;
  const status = (item: typeof current) => {
    if (item.invalid) return 'Проверьте номер и текст';
    if (item.stale) return 'Текст изменён';
    if (!item.rows.length && item.saved?.status !== 'outside') return 'Нет работы';
    return labels[item.saved?.status ?? 'pending'];
  };
  const save = (patch: Partial<ScopeDecision>) => {
    const decision: ScopeDecision = { text: current.text, rows: current.rows,
      status: current.saved?.status ?? 'pending', reason: current.saved?.reason ?? '', ...patch };
    change({ scopeReviews: { ...p.scopeReviews, [p.scopeVersion]: { ...reviews, [current.id]: decision } } });
  };
  const noWork = items.filter(i => !i.rows.length || i.stale || i.invalid);
  const pending = items.filter(i => !i.confirmed);
  return <Stack gap="xs">
    <div>Согласовано по № {p.scopeVersion} · <b>{rub(offer.amount)}</b> · Текущая смета {rub(amount)}
      {delta !== 0 && <strong> · Разница {delta > 0 ? '+' : ''}{rub(delta)}</strong>}
    </div>
    <b role="status">Соответствуют смете · {items.length - pending.length} из {items.length} · Работ без пункта · {missing.length}</b>
    {!!missing.length && <details><summary>Работы без актуальной связи с ТЗ ({missing.length})</summary>
      {missing.map(({ row, index }) => <div key={index}>{workLabel(row, index)}</div>)}
    </details>}
    {!!noWork.length && <div>Пункты без актуальной работы · {noWork.map(i => i.id).join(', ')}</div>}
    {!compact && items.some(i => i.stale) && <Group gap="xs">
      <strong>Изменён текст</strong>
      {items.filter(i => i.stale).map(i => <Button key={i.id} variant="light" size="xs" onClick={() => select(i.id)}>{i.id}</Button>)}
    </Group>}
    {!!removed.length && <details><summary>Исчезли из ТЗ · {removed.join(', ')}</summary>
      {removed.map(id => <p key={id}>{id} · {reviews[id].text} · {labels[reviews[id].status]} · {reviews[id].reason}</p>)}
    </details>}
    {!!unnumbered.length && <details><summary>Строки без номера в требованиях ({unnumbered.length})</summary>
      {unnumbered.map((line, i) => <div key={i}>{line}</div>)}
    </details>}
    {!current && <small>Добавьте в ТЗ пункты с новой строки в формате «FR-1 Поиск по каталогу» или «NFR-1 Время ответа».</small>}
    {compact && pending.map(i => <div key={i.id}>{i.id} · {status(i)} · {i.text}</div>)}
    {!compact && current && <>
      <NativeSelect label="Пункт ТЗ" value={current.id} onChange={e => select(e.target.value)}
        data={items.map(i => ({ value: i.id, label: `${i.id} · ${status(i)} · ${i.text}` }))} />
      <b>{current.id} · {current.text}</b>
      {current.invalid ? <strong>Для сверки нужен уникальный номер и текст пункта.</strong> : current.stale ? <>
        <div>Было · {current.saved?.text}</div>
        <div>Прежнее решение · {labels[current.saved!.status]} · {current.saved?.reason}</div>
        {current.rows.map(n => <div key={n}>{workLabel(offer.rows[n], n)}</div>)}
        <Group><Button variant="light" onClick={() => save({ status: 'pending' })}>Сверить новый текст</Button></Group>
      </> : <>
        <fieldset><legend>Работы редакции № {p.scopeVersion}</legend>
          {works.map(({ row, index }) => <Checkbox key={index} checked={current.rows.includes(index)}
            label={workLabel(row, index)} onChange={e => save({ status: 'pending', rows: e.target.checked
              ? [...current.rows, index] : current.rows.filter(n => n !== index) })} />)}
        </fieldset>
        <NativeSelect label="Решение менеджера" value={current.saved?.status ?? 'pending'}
          data={Object.entries(labels).map(([value, label]) => ({ value, label,
            disabled: value === 'outside' ? !!current.rows.length : value !== 'pending' && !current.rows.length }))}
          onChange={e => save({ status: e.target.value as ScopeDecision['status'] })} />
        <TextInput label="Основание решения" placeholder="Пункт договора, протокол или вопрос клиенту" maxLength={4000}
          value={current.saved?.reason ?? ''} onChange={e => save({ reason: e.target.value })} />
        <small>Решение фиксирует результат сверки. Стоимость меняется только в смете.</small>
      </>}
    </>}
  </Stack>;
}
