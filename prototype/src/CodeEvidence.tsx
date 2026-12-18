import { useEffect, useState } from 'react';
import { readClauses } from './scope';
import { Button, Group, NativeSelect, Stack, Textarea, TextInput } from '@mantine/core';
import { randomId } from '@mantine/hooks';
import type { CodeEvidence, Props } from './project';

import { evidenceRecords, projectReport, result } from './handoff';

export function CodeEvidencePanel({ p, change }: Pick<Props, 'p' | 'change'>) {
  const [claim, setClaim] = useState('');
  const [requirement, setRequirement] = useState('');
  const source = readClauses(p.spec);
  const { clauses, duplicates } = source;
  const wording = clauses.get(requirement) ?? '';
  const [snapshot, setSnapshot] = useState(p.head ? 'head' : 'base');
  const [path, setPath] = useState('');
  const [start, setStart] = useState('1');
  const [end, setEnd] = useState('1');
  const [finding, setFinding] = useState<CodeEvidence['finding']>('not_checked');
  const [note, setNote] = useState('');
  const [file, setFile] = useState<File>();
  const [lines, setLines] = useState<string[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!file) return;
    let active = true;
    file.arrayBuffer().then(bytes => {
      if (!active) return;
      const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
      setLines(text.replace(/(?:\r\n?|\n)$/, '').split(/\r\n?|\n/));
    }).catch(() => { if (active) setError('Не удалось прочитать файл в UTF-8.'); });
    return () => { active = false; };
  }, [file]);
  const validRange = /^[1-9]\d*$/.test(start) && /^[1-9]\d*$/.test(end) &&
    +start <= +end && +end <= Math.min(lines.length, 2_000_000);
  const excerpt = validRange ? lines.slice(+start - 1, +end).join('\n') : '';
  const [stand, setStand] = useState('');
  const [observation, setObservation] = useState('');
  const ref = snapshot === 'base' ? p.base.trim() : p.head.trim();
  const entries = p.codeEvidence ?? [];
  const records = evidenceRecords(p, source);
  const resetFile = () => { setFile(undefined); setLines([]); setError(''); setObservation(''); setFinding('not_checked'); };
  const invalidRef = !ref || /^(head|main|master)$/i.test(ref) || p.base.trim() === p.head.trim();
  const groups = [...new Set(entries.map(e => e.claim))];
  return <section className="scope">
    <h3>Свидетельства по исходному коду</h3>
    <small>Ручная сверка. Укажите неизменяемую версию, путь, строки и вывод. Само совпадение строки не доказывает работу на стенде.</small>
    <Stack gap="sm">
      <TextInput label="Проверяемое утверждение" value={claim} maxLength={300} onChange={e => setClaim(e.target.value)} />
      <NativeSelect label="Требование, если есть" value={requirement} data={[{value:'', label:'Без привязки'},
        ...Array.from(clauses.keys()).filter(id => !duplicates.has(id) && clauses.get(id)).map(id => ({value:id,label:id}))]}
        onChange={e => setRequirement(e.target.value)} />
      {requirement && <Textarea label="Ожидаемое поведение по ТЗ" value={wording} readOnly />}
      <NativeSelect label="Снимок кода" value={snapshot} data={[
        { value: 'base', label: `Было · ${p.base || 'версия не указана'}` },
        { value: 'head', label: `Стало · ${p.head || 'версия не указана'}` },
      ]} error={invalidRef ? 'Укажите разные фиксированные версии в основе руководства.' : undefined}
        onChange={e => { resetFile(); setSnapshot(e.target.value); }} />
      <TextInput label="Репозиторий" placeholder="Discovery-to-Specification" value={p.repo} readOnly />
      <TextInput label="Файл в репозитории" placeholder="web/components/AppShell.tsx" value={path}
        maxLength={1000} onChange={e => setPath(e.target.value)} />
      <label>Локальный файл снимка
        <input type="file" style={{display:'block',maxWidth:'100%'}} onChange={e => {
          const selected = e.target.files?.[0];
          e.target.value = '';
          resetFile(); setFile(selected);
          if (selected && !path) setPath(selected.name);
        }} />
      </label>
      {file && <small>{file.name} · {lines.length} строк. Проверьте принадлежность файла выбранной версии.</small>}
      {error && <small role="alert">{error}</small>}
      <Group grow>
        <TextInput label="Первая строка" type="number" min={1} value={start} onChange={e => setStart(e.target.value)} />
        <TextInput label="Последняя строка" type="number" min={1} value={end} onChange={e => setEnd(e.target.value)} />
      </Group>
      <NativeSelect label="Результат проверки" value={finding} data={Object.entries(result).map(([value, label]) => ({value,label}))}
        onChange={e => setFinding(e.target.value as CodeEvidence['finding'])} />
      <Textarea label="Проверенный фрагмент" minRows={4} value={excerpt} readOnly
        error={lines.length && !validRange ? 'Диапазон выходит за границы файла.' : excerpt.length > 20000 ? 'Выберите до 20 000 символов.' :
          file && path.trim().split(/[\\/]/).pop() !== file.name ? 'Имя файла не совпадает с путём.' : undefined} />
      <TextInput label="Ограничение или пояснение" value={note} maxLength={4000} onChange={e => setNote(e.target.value)} />
      <TextInput label="Адрес проверенного стенда, если есть" placeholder="https://..." value={stand} maxLength={2000}
        onChange={e => setStand(e.target.value)} />
      <TextInput label="Версия стенда" placeholder={ref} value={p.build} readOnly />
      <TextInput label="Что проверили на стенде" value={observation} maxLength={4000}
        onChange={e => setObservation(e.target.value)} />
      <Button disabled={!claim.trim() || !p.repo.trim() || invalidRef || !note.trim() || !excerpt.trim() || excerpt.length > 20000 ||
        !file || path.trim().split(/[\\/]/).pop() !== file.name || (!!requirement && (!wording || duplicates.has(requirement))) ||
        (!!observation.trim() && (!stand.trim() || p.build.trim() !== ref))} onClick={async () => {
        const bytes = new TextEncoder().encode(excerpt);
        const digest = [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map(x => x.toString(16).padStart(2, '0')).join('');
        const entry: CodeEvidence = { id: randomId(), claim: claim.trim(), requirement: requirement.trim(), ref,
          repo: p.repo.trim(), path: path.trim().replaceAll('\\', '/'), start: Number(start), end: Number(end), finding,
          note: note.trim(), excerpt, digest, wording, stand: stand.trim(), build: p.build.trim(), observation: observation.trim() };
        change({ codeEvidence: [...entries, entry] });
        setNote(''); resetFile();
      }}>Добавить свидетельство</Button>
    </Stack>
    <h3>Проектное решение</h3>
    <small>По каждому пункту ТЗ в черновик войдут последние решения, ссылки на материалы и проверки кода. Без кода можно скачать описание требований.</small>
    <Group><Button variant="default" disabled={!entries.length && !clauses.size && !p.decisions?.length}
      onClick={() => download('Проектное-решение.md', projectReport(p, source, records))}>
      Скачать черновик
    </Button></Group>
    {groups.map(group => {
      const versions = records.filter(e => e.claim === group);
      return <article key={group} className="evidence-group">
        <b>{group}</b>
        {['Было','Стало'].filter(label => !versions.some(e => e.status.startsWith(label))).map(label =>
          <div key={label}>{label} · Свидетельство не добавлено</div>)}
        {versions.map(item => {
          return <div key={item.id}>
            <b>{item.status} · {result[item.finding]}</b>
            <div>{item.requirement} · {item.repo} · {item.ref} · {item.path}:{item.start}-{item.end}<br />{item.note}</div>
            <pre className="pre">{item.excerpt}</pre>
            {item?.observation && <small>Стенд {item.stand} · {item.build} · {item.observation}</small>}
          </div>;
        })}
      </article>;
    })}
  </section>;
}

function download(name: string, text: string) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([text], { type: 'text/markdown;charset=utf-8' }));
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}
