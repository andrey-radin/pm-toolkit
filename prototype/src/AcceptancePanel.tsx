import { useState } from 'react';
import { Button, Group, NativeSelect, Stack, Textarea, TextInput } from '@mantine/core';
import { addCriterion, acceptancePlan, statuses, type AcceptanceCheck } from './acceptance';
import { readClauses } from './scope';
import type { Props } from './project';

export function Acceptance({ p, change, go }: Props) {
  const [selected, select] = useState('');
  const [reqId, setReqId] = useState('');
  const [criterion, setCriterion] = useState('');
  const [notice, setNotice] = useState('');
  const checks = p.checks ?? [];
  const { rows, unmatched, removed, requirements } = acceptancePlan(readClauses(p.spec), p.appendix ?? '', checks);
  const row = rows.find(item => item.key === selected) ?? rows[0];
  const ids = [...new Set(rows.map(item => item.id))];
  const activeId = ids.includes(reqId) ? reqId : ids[0] ?? '';
  const add = () => {
    if (!criterion.trim() || !activeId) return;
    const next = addCriterion(p.appendix ?? '', activeId, criterion);
    if (next === (p.appendix ?? '')) {
      setNotice(`Номер ${activeId} повторяется в приложении. Исправьте заголовки перед добавлением.`);
      return;
    }
    change({ appendix: next });
    setCriterion('');
    setNotice(`Критерий добавлен к ${activeId}.`);
  };
  const total = rows.filter(r => r.initial.criterion).length;
  const passed = rows.filter(r => r.current?.status === 'passed').length;
  const gaps = rows.filter(r => !r.current || ['blocked', 'clarify'].includes(r.current.status));
  const failed = rows.filter(r => r.current?.status === 'failed').length;
  return <Stack style={{ overflowWrap: 'anywhere' }}>
    <article><Stack gap="sm">
      <h2>Критерии приёмки</h2>
      <Group align="end" className="criterion-add">
        <NativeSelect label="Требование" value={activeId} onChange={e => setReqId(e.target.value)}
          data={ids} disabled={!ids.length} />
        <TextInput label="Новый критерий" style={{ flex: 1 }} value={criterion}
          onChange={e => { setCriterion(e.target.value); setNotice(''); }}
          onKeyDown={e => { if (e.key === 'Enter') add(); }}
          placeholder="Дано: …; Когда: …; Тогда: …" />
        <Button disabled={!criterion.trim() || !ids.length} onClick={add}>
          Добавить критерий
        </Button>
      </Group>
      <small>Критерий добавится в приложение к ТЗ и появится в сценариях ниже.</small>
      {notice && <small role="status">{notice}</small>}
      <details><summary>Импорт реестра Markdown</summary>
        <Textarea label="Приложение к ТЗ" description="Вставьте реестр в формате Markdown. Укажите номер и название требования, ниже — каждый критерий с новой строки через дефис."
          placeholder={'### FR-1 Поиск\n- В выдаче видны опубликованные материалы.'} minRows={4} maxLength={2000000}
          value={p.appendix ?? ''} onChange={e => change({ appendix: e.target.value })} />
        <small>Номера сверяются с ТЗ. Если в ТЗ ещё нет нумерованных пунктов, источником служит приложение.</small>
      </details>
      <Group><Button variant="default" onClick={() => go('ТЗ')}>Перейти к ТЗ</Button></Group>
      {!!unmatched.length && <details open><summary>Не удалось разобрать строк: {unmatched.length}</summary>
        <div className="pre">{unmatched.join('\n')}</div></details>}
      {!!removed.length && <details><summary>Проверки вне текущего приложения: {removed.length}</summary>
        {removed.map(check => <Previous key={check.key} check={check} />)}</details>}
    </Stack></article>
    {!!row && <article><Stack gap="sm">
      <h2>Сценарии · {requirements} требований, {total} критериев</h2>
      <div role="status">Выполнено: {passed} · Не выполнено: {failed} · Готово к проверке: {rows.filter(r => r.current?.status === 'ready').length} · Пробелы: {gaps.length}</div>
      <NativeSelect label="Требование и номер критерия" value={row.key} onChange={e => select(e.target.value)}
        data={rows.map(r => ({ value: r.key, label: `${r.key} · ${r.label} · ${r.initial.criterion.slice(0, 85)}` }))} />
      <b>{row.id} · {row.initial.wording}</b>
      <div>{row.initial.criterion}</div>
      {row.gap && <strong role="alert">{row.gap}. Исправьте ТЗ или приложение.</strong>}
      {(row.stale || row.gap) && row.previous && <details open><summary>Прежняя проверка не засчитана</summary><Previous check={row.previous} /></details>}
      {!row.gap && <Editor key={JSON.stringify([row.key, row.initial.wording, row.initial.criterion])}
        initial={row.initial} alternative={row.alternative} save={check => change({checks: [...checks.filter(c => c.key !== check.key), check]})} />}
    </Stack></article>}
  </Stack>;
}

function Previous({ check }: { check: AcceptanceCheck }) {
  return <p>{check.key} · {check.wording} · {check.criterion}<br />{check.given} → {check.action} → {check.expected}<br />
    {statuses[check.status]} · {check.evidence}</p>;
}

function Editor({ initial, alternative, save }: {
  initial: AcceptanceCheck; alternative: boolean; save: (check: AcceptanceCheck) => void;
}) {
  const [draft, setDraft] = useState(initial);
  const [saved, setSaved] = useState(false);
  const patch = (values: Partial<AcceptanceCheck>) => { setDraft({ ...draft, ...values }); setSaved(false); };
  const gap = draft.status === 'clarify' || draft.status === 'blocked';
  const incomplete = !gap && ![draft.given, draft.action, draft.expected].every(s => s.trim());
  const missingEvidence = draft.status !== 'ready' && !draft.evidence.trim();
  const field = (name: 'given' | 'action' | 'expected', label: string) => <Textarea label={label} value={draft[name]}
    required={!gap} autosize maxLength={name === 'expected' ? 20000 : 4000} onChange={e => patch({ [name]: e.target.value,
      ...(['passed','failed'].includes(draft.status) ? {status: 'ready' as const, evidence: ''} : {}) })} />;
  return <Stack gap="sm">
    {alternative && <strong>В критерии есть «или». Проверьте смысл условия. Если нужно выбрать вариант, оставьте «Уточнить» до решения заказчика.</strong>}
    {field('given', 'Дано · условия и данные')}
    {field('action', 'Когда · действие')}
    {field('expected', 'Тогда · ожидаемый результат')}
    <NativeSelect label="Статус сценария" value={draft.status} data={Object.entries(statuses).map(([value,label]) => ({value,label}))}
      onChange={e => patch({ status: e.target.value as AcceptanceCheck['status'], evidence: '' })} />
    <Textarea label={gap ? 'Что уточнить или подготовить' : 'Фактический результат и подтверждение'}
      description={gap ? 'Назовите недостающее условие.' : 'Укажите наблюдение, версию стенда или ссылку на протокол.'}
      required={draft.status !== 'ready'} value={draft.evidence} maxLength={4000} onChange={e => patch({evidence:e.target.value})} />
    <Group><Button disabled={incomplete || missingEvidence} onClick={() => { save(draft); setSaved(true); }}>Записать сценарий</Button>
      <small>{saved ? 'Сценарий добавлен в проект' : 'Запишите изменения до перехода к другому критерию.'}</small></Group>
  </Stack>;
}
