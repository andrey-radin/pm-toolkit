import { Fragment, useState } from 'react';
import { pageMaterials } from './snapshots';
import { Tracker } from './TrackerPanel';
import { Button, Group, NativeSelect, Stack, TextInput } from '@mantine/core';
import { defaults, download, Offer, Props, Reply, Role, Row, row } from './project';
import { hoursText, taskBudgets, teamBrief } from './offer';
import { availability, bill, calculate, capacity, cost, defaultPage, pageGroups, participant, planned, proposal, roleKeys, roles, rub, schedule, specialist, sum, teamRoles, waitModes, workbook } from './offer';

function Plan({ offer }: { offer: Offer }) {
  if (!offer.assignments?.length) return null;
  return <div className="sheet"><table aria-label="План по страницам">
    <thead><tr><th>Страница или функция</th><th>Участник или событие</th><th>Часы</th><th>Рабочие дни</th></tr></thead>
    <tbody>{offer.assignments.map(a => <tr key={`${a.role}-${a.page}`}>
      <td>{a.page}</td><td>{participant(a)}</td><td>{a.role === 'review' ? '—' : a.hours}</td>
      <td>{a.start === a.end ? a.start : `${a.start}–${a.end}`}</td>
    </tr>)}</tbody>
  </table></div>;
}

const numeric = (value: string) => Math.max(0, Math.round(Number(value) * 100) / 100);

function TaskBudgets({ offer, setPercent, version }: {
  offer: Offer; version?: number;
  setPercent?: (value: number | undefined, row?: Row, role?: Role) => void;
}) {
  const tasks = taskBudgets(offer);
  if (!tasks.length) return null;
  return <Stack gap="xs">
    <h2>Лимиты на первую сдачу</h2>
    <small>На исполнение поставьте часы из столбца «Первая сдача». Обе итерации уже входят в смету. Часы на правки выделяйте по мере поступления замечаний.</small>
    {setPercent && <TextInput label="Резерв на обе итерации, %" description="Общий для проекта. Для отдельной работы можно указать свой процент или очистить поле, чтобы вернуть общий."
      type="number" min={0} max={99} step="0.01" value={offer.settings?.reservePercent}
      onChange={e => setPercent(Math.min(99, numeric(e.target.value)))} />}
    <div className="sheet"><table aria-label="Лимиты задач">
      <thead><tr><th>Работа</th><th>Роль</th><th>По смете</th><th>Резерв, %</th><th>Первая сдача</th><th>Правки 1</th><th>Правки 2</th></tr></thead>
      <tbody>{tasks.map(({ row, role, total, percent, initial, first, second }) => {
        const name = `${row.page} / ${row.feature}`;
        return <tr key={`${row.id}-${role}`}>
          <td>{name}</td><td>{roles[role]}</td><td>{hoursText(total)}</td>
          <td>{setPercent ? <input type="number" min={0} max={99} step="0.01" aria-label={`Резерв ${roles[role]} ${name}`}
            placeholder={String(percent)} value={row.reservePercent?.[role] ?? ''}
            onChange={e => setPercent(e.target.value === '' ? undefined : Math.min(99, numeric(e.target.value)), row, role)} /> : percent}</td>
          <td><b>{hoursText(initial)}</b></td><td>{hoursText(first)}</td><td>{hoursText(second)}</td>
        </tr>;
      })}</tbody>
    </table></div>
    {tasks.some(t => !t.second) && <small>Для некоторых работ резерв не покрывает обе итерации. Проверьте лимиты с нулевыми часами.</small>}
    {version && <Button variant="default" onClick={() => download(`Задачи-${version}.md`, teamBrief(offer, version))}>Скачать постановки для команды</Button>}
  </Stack>;
}

export function Estimate({ p, change }: Props) {
  const [source, setSource] = useState('');
  const [error, setError] = useState('');
  const [newRow, setNewRow] = useState('');
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const toggle = (id: string) => setExpanded((current) => {
    const next = new Set(current);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    return next;
  });
  const materials = p.sources.map((s, i) => ({ ...s, id: s.id || `local-${i}` }));
  const pages = pageMaterials(p.snapshots);
  materials.push(...pages);
  if (p.spec) materials.push({ id: 'spec', kind: 'ТЗ', title: 'ТЗ проекта', text: p.spec });
  const selected = materials.find(s => s.id === source);
  const draft = p.rows.map((r, i) => r.id ? r : { ...r, id: `legacy-${i}` });
  const offer = calculate({ ...p, rows: draft });
  const { rows, amount, vat, amountWithVat, hours } = offer;
  const settings = { ...defaults, ...p.offerSettings };
  const designs = pageGroups(rows, settings.styleRow).filter(page => page.design);
  const first = defaultPage(designs);
  const version = p.versions.length;
  const lastVersion = p.versions.at(-1);
  const offerKey = (o: Offer) => JSON.stringify({
    rows: o.rows.map(r => [r.page, r.feature, r.design, r.dev, r.included, r.independent, r.reservePercent, r.answers]),
    rate: o.rate, amount: o.amount, vat: o.vat, hours: o.hours, planned: o.plannedHours, days: o.days, finish: o.finish,
  });
  const saved = !!lastVersion && offerKey(lastVersion) === offerKey(offer);
  const incompleteRows = draft.flatMap((r, i) => r.included && (!r.page.trim() || !r.feature.trim()) ? [i + 1] : []);
  const invalid = incompleteRows.length > 0;
  const move = (i: number, to: number) => {
    const next = [...draft];
    next.splice(to, 0, ...next.splice(i, 1));
    change({ rows: next });
  };
  const remove = (i: number) => change({ rows: draft.filter((_, n) => n !== i) });
  const append = (page: string, feature = '') => {
    const added = { ...row(page, feature), sourceId: selected?.id, sourceTitle: selected?.title };
    setNewRow(added.id);
    setExpanded((current) => new Set(current).add(added.id));
    change({ rows: [...draft, added] });
  };
  return <Stack className="estimate">
    <div className="estimate-summary" aria-label="Итог сметы">
      <div><small>Итого с НДС {settings.vatRate}%</small><strong>{rub(amountWithVat ?? amount)}</strong><small>{hours} ч · без НДС {rub(amount)} · НДС {rub(vat ?? 0)}</small></div>
      <div><small>Срок</small><b>{schedule(offer)}</b><small>Управление {settings.management}% · резерв на правки {settings.reservePercent}%</small></div>
      <Button disabled={!rows.length || invalid || !p.rate || !hours || saved} onClick={() => change({ rows: draft, versions: [...p.versions, offer] })}>{saved ? `Редакция № ${version} сохранена` : 'Сохранить редакцию сметы'}</Button>
      {invalid && <small className="summary-validation">Заполните страницу и функцию у работ {incompleteRows.join(', ')} или снимите отметку «В расчёте».</small>}
    </div>
    <h2>Состав работ</h2>
    <Group align="end">
      <NativeSelect label="Основание для новых работ" value={source} onChange={e => setSource(e.target.value)}
        data={[{ value: '', label: 'Ввести вручную' }, ...materials.map(s => ({ value: s.id, label: s.title }))]} />
      <Button variant="default" onClick={() => append('')}>+ Страница</Button>
      <Button variant="default" onClick={() => append(draft.at(-1)?.page ?? '')}>+ Функция</Button>
    </Group>
    {selected && <details open><summary>{selected.title}</summary>
      <small style={{overflowWrap:'anywhere'}}>{pages.find(s => s.id === selected.id)?.reference}</small>
      <p className="offer-source">{selected.text || selected.fileName}</p>
      {selected.text && <Button variant="light" onClick={() => append('', selected.text.slice(0, 200))}>Добавить текст в смету</Button>}
    </details>}
    <small>Работ в расчёте — {rows.length}. Введите исходные часы. Ответ исполнителя меняет план после принятия.</small>
    <div className="sheet estimate-rows"><table aria-label="Работы сметы">
      <thead><tr>{['Вкл.', 'Страница / этап', 'Функция', 'Дизайн, ч', 'Разработка, ч', 'План, ч', 'К оплате, ч', 'Сумма', 'Порядок'].map(h => <th key={h} className={['Дизайн, ч', 'Разработка, ч', 'План, ч', 'К оплате, ч', 'Сумма'].includes(h) ? 'num' : undefined}>{h}</th>)}</tr></thead>
      <tbody>{draft.map((r, i) => {
        const edit = (patch: Partial<Row>) => change({ rows: draft.map(a => a.id === r.id ? { ...a, ...patch } : a) });
        const incomplete = !r.page.trim() || !r.feature.trim();
        const open = expanded.has(r.id);
        const plan = sum(r);
        const payable = bill(plan, offer.minimum);
        return <Fragment key={r.id}>
          <tr className={[r.included ? '' : 'muted', incomplete && r.included ? 'row-incomplete' : '', open ? 'row-open' : ''].filter(Boolean).join(' ')}>
            <td data-label="В расчёте"><input type="checkbox" aria-label={`Включить ${i + 1}`} checked={r.included} onChange={e => edit({ included: e.target.checked })} /></td>
            <td data-label="Работа" colSpan={2}>
              <button type="button" className="row-summary" aria-expanded={open} aria-controls={`row-editor-${r.id}`} onClick={() => toggle(r.id)}>
                <b>{r.page.trim() || 'Без страницы'} · {r.feature.trim() || 'Без функции'}</b>
                <small>{r.sourceTitle || 'Без источника'}{r.independent ? ' · отдельная задача' : ''}{incomplete ? ' · заполните поля' : ''}</small>
              </button>
            </td>
            <td data-label="Дизайн, ч" className="num">{r.design}</td>
            <td data-label="Разработка, ч" className="num">{r.dev}</td>
            <td data-label="План, ч" className="num">{r.included ? plan : '—'}</td>
            <td data-label="К оплате, ч" className="num">{r.included ? payable : '—'}</td>
            <td data-label="Сумма" className="num">{r.included ? rub(cost(payable, p.rate)) : '—'}</td>
            <td data-label="Порядок">
              <Button size="compact-sm" variant="subtle" aria-label={`${open ? 'Свернуть' : 'Изменить'} строку ${i + 1}`} onClick={() => toggle(r.id)}>
                {open ? 'Свернуть' : 'Изменить'}
              </Button>
            </td>
          </tr>
          {open && <tr className="row-editor" id={`row-editor-${r.id}`}>
            <td colSpan={9}>
              <div className="row-editor-grid">
                <TextInput label="Страница / этап" value={r.page} autoFocus={r.id === newRow}
                  onChange={e => edit({ page: e.target.value })} error={!r.page.trim() ? 'Укажите страницу' : undefined} />
                <TextInput label="Функция" value={r.feature}
                  onChange={e => edit({ feature: e.target.value })} error={!r.feature.trim() ? 'Укажите функцию' : undefined} />
                <NativeSelect label="Источник" value={r.sourceId ?? ''}
                  data={[{ value: '', label: 'Без источника' }, ...materials.map(s => ({ value: s.id, label: s.title }))]}
                  onChange={e => edit({ sourceId: e.target.value, sourceTitle: materials.find(s => s.id === e.target.value)?.title })} />
                <label className="separate-work"><input type="checkbox" checked={!!r.independent}
                  onChange={e => edit({ independent: e.target.checked })} /> Отдельная задача</label>
                {roleKeys.map(role => {
                  const a = r.answers?.[role];
                  const label = `${roles[role]} ${i + 1}`;
                  const update = (answer?: Reply) => edit({ answers: { ...r.answers, [role]: answer }, ...(role === 'dev' ? { reply: undefined } : {}) });
                  const stale = a && !a.decision && a.version !== version;
                  const original = stale && a.version ? p.versions[a.version - 1]?.rows.find(item => item.id === r.id) : undefined;
                  return <div key={role} className="row-role">
                    <TextInput type="number" min="0" step="0.01" label={`${roles[role]}, ч`} value={String(r[role] ?? '')}
                      onChange={e => edit({ [role]: numeric(e.target.value) })} />
                    <details><summary>Ответ {a ? `${a.hours} ч` : role === 'dev' && r.reply != null ? `${r.reply} ч (учтён)` : '—'}</summary>
                      <Stack gap="xs">
                        <input type="number" min="0" step="0.01" aria-label={`Ответ ${label}`} value={a?.hours ?? ''} placeholder="Часы"
                          onChange={e => update(e.target.value === '' ? undefined : { hours: numeric(e.target.value), version: a?.version ?? version })} />
                        {a && <>
                          <NativeSelect label="К редакции" value={a.version} data={Array.from({ length: version + 1 }, (_, n) => ({ value: String(n), label: n ? `№ ${n}` : 'Исходная' }))}
                            onChange={e => update({ ...a, version: Number(e.target.value), decision: undefined })} />
                          <TextInput label="Причина" value={a.reason ?? ''} onChange={e => update({ ...a, reason: e.target.value })} />
                          {stale && <small>Было {original ? `${planned(original, role)} ч` : a.version ? '—' : `${r[role]} ч`}. Сейчас {planned(r, role)} ч.</small>}
                          <Button size="xs" disabled={a.decision === 'accept'} onClick={() => update({ ...a, decision: 'accept' })}>{stale ? 'Сверено, принять' : 'Принять'}</Button>
                          <Button size="xs" variant="default" disabled={a.decision === 'reject'} onClick={() => update({ ...a, decision: 'reject' })}>Отклонить</Button>
                        </>}
                      </Stack>
                    </details>
                    {a && <small>{a.decision === 'accept' ? 'Принято' : a.decision === 'reject' ? 'Отклонено' : stale ? 'Нужна сверка' : 'На проверке'}</small>}
                  </div>;
                })}
                <div className="row-actions">
                  {[-1, 1].map(d => <Button key={d} size="compact-sm" variant="subtle" aria-label={`Строка ${i + 1} ${d < 0 ? 'вверх' : 'вниз'}`}
                    disabled={!draft[i + d]} onClick={() => move(i, i + d)}>{d < 0 ? '↑' : '↓'}</Button>)}
                  <Button size="compact-sm" variant="subtle" color="red" aria-label={`Удалить строку ${i + 1}`} onClick={() => remove(i)}>✕</Button>
                </div>
              </div>
            </td>
          </tr>}
        </Fragment>;
      })}</tbody>
    </table></div>
    {!!offer.warnings?.length && <article role="status"><b>Проверьте состав</b><ul>{offer.warnings.map(w => <li key={w}>{w}</li>)}</ul></article>}
    <Group>
      <TextInput label="Ставка, ₽/ч без НДС" type="number" min={0} value={p.rate} onChange={e => change({ rate: numeric(e.target.value) })} />
      <TextInput label="НДС, %" type="number" min={0} max={100} step="0.01" value={settings.vatRate}
        onChange={e => change({ offerSettings: { ...settings, vatRate: Math.min(100, numeric(e.target.value)) } })} />
      <TextInput label="Управление, %" type="number" min={0} value={settings.management} onChange={e => change({ offerSettings: { ...settings, management: numeric(e.target.value) } })} />
    </Group>
    <details className="estimate-options"><summary>Резервы и лимиты на правки · {settings.reservePercent}%</summary>
    <TaskBudgets offer={offer} setPercent={(value, target, role) => {
      if (target && role) {
        change({ rows: draft.map(r => r.id === target.id ? { ...r, reservePercent: { ...r.reservePercent, [role]: value } } : r) });
      } else if (value != null) {
        change({ offerSettings: { ...settings, reservePercent: value } });
      }
    }} /></details>
    <details className="estimate-options"><summary>Команда и сроки · {schedule(offer)}</summary><Stack gap="sm">
    <TextInput label="Дата начала" type="date" value={settings.start} onChange={e => change({ offerSettings: { ...settings, start: e.target.value } })} />
    <h2>Команда проекта</h2>
    <small>Сколько часов в неделю каждый специалист может выделить на этот проект? Добавляйте тех, между кем можно разделить работу. Для срока нужны часы только задействованных ролей.</small>
    <div className="offer-team">{teamRoles.map(role => {
      const people = availability(settings, role);
      const weekly = capacity(settings, role);
      const update = (next: typeof people) => change({ offerSettings: { ...settings, [`${role}Week`]: next } });
      return <article key={role}><Stack gap="xs">
        <b>{specialist[role]} · {weekly == null ? 'часы не указаны' : `${weekly} ч/нед.`}</b>
        {people.map((value, i) => {
          const label = `${specialist[role]} ${i + 1}`;
          return <Group key={i} wrap="nowrap" gap="xs" align="end">
            <TextInput flex={1} label={`${label}, ч/нед.`} placeholder="Часы" type="number" min={0} max={120} step="0.01"
              value={value ?? ''} onChange={e => update(people.map((h, j) => j !== i ? h :
                e.target.value === '' ? null : Math.min(120, numeric(e.target.value))))} />
            {people.length > 1 && <Button variant="default" aria-label={`Убрать ${label}`} onClick={() => update(people.filter((_, j) => j !== i))}>−</Button>}
          </Group>;
        })}
        <Button variant="light" aria-label={`Добавить специалиста — ${specialist[role]}`} onClick={() => update([...people, null])}>+ Специалист</Button>
      </Stack></article>;
    })}</div>
    <h2>Порядок работ</h2>
    {first && <NativeSelect label="Какая страница задаёт общие стили?"
      value={settings.styleRow === 'ready' || designs.some(d => d.id === settings.styleRow) ? settings.styleRow : ''}
      data={[{ value: '', label: `Автоматически — ${first.page}` }, { value: 'ready', label: 'Стили уже готовы' },
        ...designs.map(d => ({ value: d.id, label: d.page }))]}
      onChange={e => change({ offerSettings: { ...settings, styleRow: e.target.value } })} />}
    {first && <Stack gap="xs">
      {settings.styleRow !== 'ready' && <>
        <NativeSelect label="Пока клиент согласовывает концепцию" value={settings.conceptWait}
          data={Object.entries(waitModes).map(([value, label]) => ({ value, label }))}
          onChange={e => change({ offerSettings: { ...settings, conceptWait: e.target.value as keyof typeof waitModes } })} />
        <TextInput label="Согласование концепции, рабочих дней" type="number" min={0} step={1} value={settings.conceptDays}
          onChange={e => change({ offerSettings: { ...settings, conceptDays: Math.floor(numeric(e.target.value)) } })} />
      </>}
      {(settings.styleRow === 'ready' || designs.length > 1) && <TextInput
        label="Ожидание ответа по каждому следующему макету, рабочих дней" type="number" min={0} step={1} value={settings.pageDays}
        description="Передаём макеты по мере готовности. При 0 вёрстку можно начать сразу. Ожидание ответа задерживает только вёрстку этого макета."
        onChange={e => change({ offerSettings: { ...settings, pageDays: Math.floor(numeric(e.target.value)) } })} />}
      <small>На ответ отводятся полные рабочие дни со следующего дня после передачи. Ожидание не оплачивается.</small>
    </Stack>}
    <small>Каждую страницу ведут один дизайнер и один разработчик. Для самостоятельной функции отметьте «Отдельная задача» в смете.</small>
    <Plan offer={offer} />
    <small>Часы распределены равномерно с понедельника по пятницу без праздников. Передача макета возможна в течение дня. Управление идёт параллельно.</small>
    </Stack></details>
    <details className="estimate-options"><summary>Условия оплаты</summary>
    <TextInput label="Условия оплаты" value={settings.terms} onChange={e => change({ offerSettings: { ...settings, terms: e.target.value } })} />
    </details>
    <small>План — {offer.plannedHours} ч, включая управление {offer.managementHours} ч. Минимум к оплате за каждую ненулевую работу, включая управление, — 0,25 ч.</small>
    <h2>Редакции и КП</h2>
    {error && <p role="alert">{error}</p>}
    {p.versions.map((saved, i) => {
      const v = { ...saved, name: saved.name ?? p.name };
      return <article key={i}>
        <Group justify="space-between">
          <b>№ {i + 1} · к оплате {v.hours} ч · {rub(v.amount)} без НДС{v.amountWithVat != null ? ` · ${rub(v.amountWithVat)} с НДС` : ''} · {schedule(v)}</b>
          <small>{i ? `Изменение к предыдущей версии ${rub(v.amount - p.versions[i - 1].amount)}` : 'Первичная версия'}</small>
        </Group>
          <Group className="version-actions">
            <Button variant="default" onClick={async () => {
              setError('');
              try { await workbook(v, i + 1); } catch { setError('Не удалось создать XLSX. Проверьте данные редакции.'); }
            }}>Скачать XLSX</Button>
            <Button onClick={() => download(`КП-${i + 1}.md`, proposal(v, i + 1))}>Скачать черновик КП</Button>
            {!v.approvedAt && <Button variant="light" onClick={() => change({ versions: p.versions.map((item, n) => i === n ? { ...item, approvedAt: new Date().toISOString() } : item) })}>Отметить согласование клиента</Button>}
          </Group>
        <details><summary>Состав и предложение</summary>
          {pages.filter(page => v.rows.some(row => row.sourceId === page.id)).map(page => <details key={page.id} style={{overflowWrap:'anywhere'}}>
            <summary>{page.title}</summary><small>{page.reference}</small><div className="pre">{page.text}</div>
          </details>)}
          <p className="offer-source">{proposal(v, i + 1)}</p>
          <TaskBudgets offer={v} version={i + 1} />
          <Plan offer={v} />
          {v.settings && teamRoles.map(role => {
            const people = availability(v.settings!, role);
            return people.some(h => h != null) && <p key={role}>{specialist[role]} · {people.map(h => h ?? '—').join(' + ')} ч/нед.</p>;
          })}
          {v.warnings?.map(w => <p key={w}>{w}</p>)}
        </details>
        {v.approvedAt && <b>Согласовано клиентом · {new Date(v.approvedAt).toLocaleDateString('ru-RU')}</b>}
        {v.approvedAt && <Tracker offer={v} version={i + 1} p={p} change={change} />}
      </article>;
    }).reverse()}
  </Stack>;
}
