import { useState } from 'react';
import { Button, Group, NativeSelect, Stack, Textarea, TextInput } from '@mantine/core';
import type { ClientChoice, DecisionCard, Project, Props } from './project';
import { readClauses } from './scope';

const letter = (i: number) => String.fromCharCode(65 + i);
const number = (i: number) => `DEC-${String(i + 1).padStart(3, '0')}`;
const option = (card: DecisionCard, i: number) => `${letter(i)} · ${card.options[i]}`;
const variants = (options: string[]) => options.map((s, i) => ({ value: String(i), label: `${letter(i)} · ${s}` }));
const blank = (label: string) => ({ value: '', label });

function status(p: Project, card: DecisionCard, source: ReturnType<typeof readClauses>) {
  const last = card.history.at(-1);
  if (!last) return 'Выбор не зафиксирован';
  if (p.questions[card.question]?.answer !== last.answer) return 'Проверить · изменился ответ';
  if (last.clause && (source.duplicates.has(last.clause) || source.clauses.get(last.clause) !== last.wording))
    return `Проверить · изменился пункт ${last.clause}`;
  return `Выбор клиента · ${option(card, last.selected)}`;
}

export function DecisionSummary({ p, go }: Pick<Props, 'p' | 'go'>) {
  if (!p.decisions?.length) return null;
  const source = readClauses(p.spec);
  return <details className="scope" open>
    <summary>Решения заказчика ({p.decisions.length})</summary>
    {p.decisions.map((card, i) => {
      const last = card.history.at(-1);
      return <p key={i}>{number(i)} · Q-{card.question + 1} · {status(p, card, source)}
        {last?.clause && ` · ${last.clause}`}{last?.impact && ` · ${last.impact}`}</p>;
    })}
    <Button variant="default" onClick={() => go('Решения')}>Открыть решения</Button>
  </details>;
}

export function Decisions({ p, change, go }: Props) {
  const cards = p.decisions ?? [];
  const [index, setIndex] = useState(cards.length - 1);
  const [question, setQuestion] = useState('0');
  const [options, setOptions] = useState(['', '']);
  const [recommended, recommend] = useState('');
  const clean = options.map(s => s.trim());
  const distinct = new Set(clean.map(s => s.toLowerCase())).size === clean.length;
  const source = readClauses(p.spec);
  const card = cards[index];
  if (!p.questions.length) return <Stack align="start">
    <p>Сначала добавьте вопрос, по которому клиенту предстоит выбрать вариант.</p>
    <Button onClick={() => go('Вопросы')}>Перейти к вопросам</Button>
  </Stack>;
  return <Stack>
    {!!cards.length && <Group align="end">
      <NativeSelect style={{ flex: '1 1 230px', minWidth: 0 }} label="Карточка решения" value={String(index)}
        data={[{ value: '-1', label: 'Новая карточка' }, ...cards.map((c, i) => ({ value: String(i),
          label: `${number(i)} · Q-${c.question + 1} · ${status(p, c, source)} · ${p.questions[c.question].text}` }))]}
        onChange={e => setIndex(Number(e.target.value))} />
      <Button variant="light" onClick={() => setIndex(-1)}>Новое решение</Button>
    </Group>}
    {card ? <RecordChoice key={index} p={p} card={card} source={source} go={go} save={entry => {
      change({ decisions: cards.map((c, i) => i === index ? { ...c, history: [...c.history, entry] } : c),
        stale: !!p.spec, approved: p.approved.filter(n => n !== 8) });
    }} /> : <article><Stack>
      <NativeSelect label="Вопрос проекта" value={question} onChange={e => setQuestion(e.target.value)}
        data={p.questions.map((q, i) => ({ value: String(i), label: `Q-${i + 1} · ${q.text}` }))} />
      {options.map((s, i) => <TextInput key={i} label={`Вариант ${letter(i)}`} value={s} maxLength={500}
        onChange={e => setOptions(options.map((v, n) => n === i ? e.target.value : v))} />)}
      <Group>
        {options.length < 26 && <Button variant="default" onClick={() => setOptions([...options, ''])}>Добавить вариант</Button>}
        {options.length > 2 && <Button variant="subtle" onClick={() => {
          if (Number(recommended) === options.length - 1) recommend('');
          setOptions(options.slice(0, -1));
        }}>Убрать последний</Button>}
      </Group>
      {!distinct && clean.every(Boolean) && <small>Укажите разные варианты.</small>}
      <NativeSelect label="Рекомендация команды" value={recommended} data={[blank('Без рекомендации'), ...variants(clean)]}
        onChange={e => recommend(e.target.value)} />
      <small>После создания карточки варианты и рекомендация сохранятся в исходном виде. Выбор клиента фиксируется отдельно.</small>
      <Group><Button disabled={!clean.every(Boolean) || !distinct} onClick={() => {
        change({ decisions: [...cards, { question: Number(question), options: clean,
          recommended: recommended === '' ? null : Number(recommended), history: [] }] });
        setIndex(cards.length);
        setOptions(['', '']);
        recommend('');
      }}>Создать карточку</Button></Group>
    </Stack></article>}
  </Stack>;
}

function RecordChoice({ p, card, source, go, save }: Pick<Props, 'p' | 'go'> & {
  card: DecisionCard; source: ReturnType<typeof readClauses>; save: (entry: ClientChoice) => void;
}) {
  const q = p.questions[card.question];
  const last = card.history.at(-1);
  const [selected, choose] = useState('');
  const [basis, setBasis] = useState('');
  const [sourceId, setSourceId] = useState('');
  const [impact, setImpact] = useState('');
  const [clause, setClause] = useState(last?.clause && source.clauses.has(last.clause) && !source.duplicates.has(last.clause) ? last.clause : '');
  const [work, setWork] = useState(last?.version ? `${last.version}/${last.row}` : '');
  const works = p.versions.flatMap((offer, v) => offer.approvedAt ? offer.rows.flatMap((row, i) => row.included === false ? [] : [{
    value: `${v + 1}/${i}`, label: `Смета № ${v + 1} · строка ${i + 1} · ${row.page} — ${row.feature}`,
  }]) : []);
  const clauses = [...source.clauses].filter(([id, text]) => text && !source.duplicates.has(id));
  return <Stack style={{ overflowWrap: 'anywhere' }}>
    <article><Stack gap="xs">
      <b>Q-{card.question + 1} · {q.text}</b>
      <div>Ответ · {q.answer || 'Ожидается'}</div>
      <div>Рекомендация команды · {card.recommended === null ? 'Нет' : option(card, card.recommended)}</div>
      <b role="status">{status(p, card, source)}</b>
      <Group><Button variant="default" onClick={() => go('Вопросы')}>К вопросам</Button></Group>
    </Stack></article>
    {q.answer.trim() && <Stack gap="sm">
      <NativeSelect label="Выбор клиента" value={selected} data={[blank('Выберите вариант'), ...variants(card.options)]}
        onChange={e => choose(e.target.value)} />
      <Textarea label="Основание выбора" placeholder="Протокол, пункт или ссылка на письмо" maxLength={4000}
        value={basis} onChange={e => setBasis(e.target.value)} />
      <NativeSelect label="Материал решения" value={sourceId} onChange={e => setSourceId(e.target.value)}
        description="Выберите сохранённый протокол или письмо. В основании укажите пункт или цитату."
        data={[blank('Без материала · требуется проверка'), ...p.sources.flatMap((s, i) => s.id ? [{
          value: s.id, label: `№ ${i + 1} · ${s.kind} · ${s.title}`,
        }] : [])]} />
      <div className="split">
        <NativeSelect label="Пункт ТЗ" value={clause} onChange={e => setClause(e.target.value)}
          data={[blank('Без привязки'), ...clauses.map(([id, text]) => ({ value: id, label: `${id} · ${text}` }))]} />
        <NativeSelect label="Работа в согласованной смете" value={work} onChange={e => setWork(e.target.value)}
          data={[blank('Без привязки'), ...works]} />
      </div>
      <Textarea label="Влияние на ТЗ и смету" maxLength={4000} value={impact} onChange={e => setImpact(e.target.value)} />
      <Group><Button disabled={!basis.trim() || !selected} onClick={() => {
        const [version, row] = work ? work.split('/').map(Number) : [0, -1];
        save({ selected: Number(selected), answer: q.answer, basis: basis.trim(), sourceId, impact: impact.trim(),
          recorded: new Date().toISOString(), clause, wording: source.clauses.get(clause) ?? '', version, row });
        choose(''); setBasis(''); setImpact(''); setSourceId('');
      }}>Зафиксировать выбор</Button></Group>
    </Stack>}
    {!!last && <section className="scope"><h3>История выбора · {card.history.length}</h3>
      {[...card.history].reverse().map(entry => <article key={entry.recorded}>
        <small>{new Date(entry.recorded).toLocaleString('ru-RU')}</small>
        <h3>{option(card, entry.selected)}</h3>
        <div>Ответ · {entry.answer}</div><div>Основание · {entry.basis}</div>
        <div>Материал · {p.sources.find(s => entry.sourceId && s.id === entry.sourceId)?.title || 'Не указан · требуется проверка'}</div>
        {entry.clause && <div>{entry.clause} · {entry.wording}</div>}
        {!!entry.version && <div>{works.find(w => w.value === `${entry.version}/${entry.row}`)?.label}</div>}
        {entry.impact && <div>Влияние · {entry.impact}</div>}
      </article>)}
    </section>}
  </Stack>;
}
