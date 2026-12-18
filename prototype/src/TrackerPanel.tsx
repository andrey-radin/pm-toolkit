import { useState } from 'react';
import { Button, Group, Stack, TextInput } from '@mantine/core';
import { download, type Offer, type Props, type Role } from './project';
import { hoursText, planned, roleKeys, roles } from './offer';
import { taskTotals, type TrackerTask } from './tracker';

type PanelProps = Pick<Props, 'p' | 'change'> & { offer: Offer; version: number };
const signed = (n: number) => (n > 0 ? '+' : '') + n.toLocaleString('ru-RU');

function Work({ p, change, offer, version, row, role }: PanelProps & { row: number; role: Role }) {
  const work = offer.rows[row];
  const plan = planned(work, role);
  const all = p.tasks ?? [];
  const tasks = all.filter(t => t.version === version && t.row === row && t.role === role);
  const { actual, delta, percent, forecast } = taskTotals(plan, tasks);
  const [editing, setEditing] = useState<TrackerTask | null>(null);
  const [number, setNumber] = useState('');
  const conflict = all.find(t => t.number !== editing?.number && t.number.toLowerCase() === number.trim().toLowerCase());
  const title = `${roles[role]} · ${work.page} / ${work.feature}`;
  const reset = (task: TrackerTask | null) => {
    setEditing(task);
    setNumber(task?.number ?? '');
  };
  return <details>
    <summary>{title} · план {hoursText(plan)} · факт {actual == null ? '—' : hoursText(actual)}</summary>
    <Stack gap="xs">
      {tasks.length > 0 && <>
        <Group aria-live="polite">
          <b>Отклонение {delta == null ? '—' : `${signed(delta)} ч`}{percent != null && ` (${signed(percent)}%)`}</b>
          <b>Прогноз {forecast == null ? '—' : hoursText(forecast)}</b>
        </Group>
        {actual == null && <small>Заполните накопленный факт по всем задачам этой работы.</small>}
        {tasks.map(task => <Group key={task.number}>
          <Button variant="light" onClick={() => reset(task)}>Изменить {task.number}</Button>
          <span>Факт {task.actual == null ? '—' : hoursText(task.actual)} · остаток {task.remaining == null ? '—' : hoursText(task.remaining)}</span>
        </Group>)}
      </>}
      <form key={editing?.number ?? ''} onSubmit={event => {
        event.preventDefault();
        if (conflict || !number.trim()) return;
        const data = new FormData(event.currentTarget);
        const text = (key: string) => String(data.get(key) ?? '').trim();
        const hours = (key: string) => text(key) === '' ? null : Number(text(key));
        const task = { version, row, role, number: number.trim(), actual: hours('actual'), remaining: hours('remaining'),
          scope: text('scope'), decision: text('decision'), acceptance: text('acceptance') };
        change({ tasks: editing ? all.map(t => t.number === editing.number ? task : t) : [...all, task] });
        event.currentTarget.reset();
        reset(null);
      }}>
        <Stack gap="xs">
          <b>{editing ? `Сверка ${editing.number}` : 'Новая задача'}</b>
          <Group grow>
            <TextInput required label="Номер в трекере" maxLength={80} value={number} onChange={e => setNumber(e.target.value)} />
            <TextInput label="Накопленный факт, ч" name="actual" type="number" step="0.01" min={0} max={1000000} defaultValue={editing?.actual ?? ''} />
            <TextInput label="Остаток, ч" name="remaining" type="number" step="0.01" min={0} max={1000000} defaultValue={editing?.remaining ?? ''} />
          </Group>
          {conflict && <small role="alert">Номер уже занят в смете № {conflict.version}, строка {conflict.row + 1}. Откройте существующую задачу.</small>}
          <TextInput label="Границы работы" name="scope" maxLength={4000} defaultValue={editing?.scope ?? work.feature} />
          <TextInput label="Решение или ссылка" name="decision" maxLength={2000} defaultValue={editing?.decision ?? ''} />
          <TextInput label="Критерии приёмки" name="acceptance" maxLength={4000} defaultValue={editing?.acceptance ?? ''} />
          <Group>
            <Button type="submit" disabled={!!conflict || !number.trim()}>{editing ? 'Сохранить изменения' : 'Добавить задачу'}</Button>
            {editing && <Button type="button" variant="default" onClick={() => reset(null)}>Отмена</Button>}
            <Button type="button" variant="default" onClick={event => {
              const data = new FormData(event.currentTarget.form!);
              const brief = [`# ${number.trim()} ${title}`, `${offer.name} · Смета № ${version} · Строка ${row + 1}`,
                `Источник — ${work.sourceTitle || 'уточнить'}`, `Общий план роли по строке — ${hoursText(plan)} на все задачи`,
                `Границы — ${data.get('scope') || 'уточнить'}`, `Решение — ${data.get('decision') || 'уточнить'}`,
                `Приёмка — ${data.get('acceptance') || 'уточнить'}`];
              download(`Постановка-${version}-${row + 1}-${role}.md`, brief.join('\n\n'));
            }}>Скачать постановку</Button>
          </Group>
        </Stack>
      </form>
    </Stack>
  </details>;
}

export function Tracker(props: PanelProps) {
  return <details>
    <summary>Задачи и факт · смета № {props.version}</summary>
    <small>Скачайте постановку для трекера и внесите номер. Для сверки откройте задачу и замените часы итогом с начала работ. Оставьте неизвестный остаток пустым, для завершённой задачи введите 0.</small>
    {props.offer.rows.map((work, row) => roleKeys.map(role => work.included !== false && planned(work, role) > 0 &&
      <Work key={`${row}-${role}`} {...props} row={row} role={role} />))}
  </details>;
}
