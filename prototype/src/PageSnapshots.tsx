import { useState } from 'react';
import { Button, Group, NativeSelect, Stack, TextInput } from '@mantine/core';
import type { Props } from './project';
import { detectPages, fragmentError, linesOf, pageMaterials, type Fragment, type Snapshot } from './snapshots';

export function SnapshotImport({p, change}: Pick<Props, 'p' | 'change'>) {
  const [kind, setKind] = useState<Snapshot['kind']>('Клиент');
  const [file, setFile] = useState<{text: string; digest: string; lines: string[]}>();
  const [path, setPath] = useState('');
  const [captured, setCaptured] = useState('');
  const [pages, setPages] = useState<Fragment[]>([]);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const snapshots = p.snapshots ?? [];
  const error = file && fragmentError(file.lines, pages);
  const duplicate = file && snapshots.findIndex(s => s.digest === file.digest && s.kind === kind &&
    pages.every(page => s.pages.some(a => a.url === page.url && a.start === page.start && a.end === page.end)));
  const edit = (i: number, patch: Partial<Fragment>) => setPages(pages.map((a, j) => i === j ? {...a,...patch} : a));
  async function read(input: File) {
    setBusy(true); setFile(undefined); setMessage('');
    try {
      const bytes = await input.arrayBuffer();
      const text = new TextDecoder('utf-8', {fatal:true, ignoreBOM:true}).decode(bytes);
      if (!text.trim()) { setMessage('Снимок пуст. Выберите файл с текстом страницы.'); return; }
      if (text.length > 2_000_000) { setMessage('В снимке больше двух миллионов символов.'); return; }
      const digest = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)), b => b.toString(16).padStart(2,'0')).join('');
      const lines = linesOf(text);
      setFile({text, digest, lines}); setPages(detectPages(lines)); setPath(input.name);
      setCaptured('');
    } catch { setMessage('Не удалось прочитать снимок. Проверьте кодировку UTF-8.'); }
    finally { setBusy(false); }
  }
  return <article style={{gridColumn:'1 / -1', minWidth:0}}><Stack gap="sm">
    <h2>Снимки страниц</h2>
    <small>Загрузите сохранённый текст сайта. Строки URL: в выгрузке Discovery разделяют страницы. Проверьте адреса и границы перед добавлением.</small>
    <Group><NativeSelect label="Чей сайт" data={['Клиент','Конкурент']} value={kind} onChange={e => setKind(e.target.value as Snapshot['kind'])} />
      <label>Файл снимка <input type="file" accept=".md,.txt" disabled={busy} style={{maxWidth:'100%'}} onChange={e => {
        const input = e.target.files?.[0]; e.target.value = ''; if (input) void read(input);
      }} /></label></Group>
    {message && <div role="status">{message}</div>}
    {file && <>
      <Group grow><TextInput label="Путь к тексту" maxLength={1000} value={path} onChange={e => setPath(e.target.value)} />
        <TextInput label="Когда получен снимок" type="datetime-local" value={captured} onChange={e => setCaptured(e.target.value)} /></Group>
      <details><summary>Проверить строки · {file.lines.length} · SHA-256 {file.digest.slice(0,12)}</summary>
        <div className="pre">{file.lines.map((line,i) => `${i+1}  ${line}`).join('\n')}</div></details>
      {pages.map((page,i) => <Group key={i} align="end" gap="xs">
        <TextInput style={{flex:'1 1 260px'}} label={`Адрес страницы ${i+1}`} value={page.url} onChange={e => edit(i,{url:e.target.value.trim()})} />
        <TextInput w={105} label={`От строки ${i+1}`} type="number" min={1} value={page.start || ''} onChange={e => edit(i,{start:Number(e.target.value)})} />
        <TextInput w={105} label={`До строки ${i+1}`} type="number" min={1} value={page.end || ''} onChange={e => edit(i,{end:Number(e.target.value)})} />
        {pages.length > 1 && <Button variant="subtle" onClick={() => setPages(pages.filter((_,j) => j !== i))}>Убрать</Button>}
      </Group>)}
      {error && <small role="alert">{error}</small>}
      {duplicate !== undefined && duplicate >= 0 && <small>Эти страницы уже доступны в снимке № {duplicate+1}.</small>}
      <Group><Button variant="default" disabled={pages.length >= 500} onClick={() => setPages([...pages,{url:'',start:1,end:file.lines.length}])}>Ещё адрес</Button>
        <Button disabled={!!error || !path.trim() || !captured || (duplicate ?? -1) >= 0 || pages.length > 500 || snapshots.length >= 500} onClick={() => {
          const snapshot = {kind, path:path.trim(), captured:new Date(captured).toISOString(), pages, digest:file.digest, text:file.text};
          change({snapshots:[...snapshots,snapshot]}); setFile(undefined); setMessage(`Снимок № ${snapshots.length+1} добавлен. Страниц — ${pages.length}.`);
        }}>Добавить снимок</Button></Group>
    </>}
  </Stack></article>;
}

export function PageLibrary({snapshots, insert}: {snapshots?: Snapshot[]; insert?: (citation:string) => void}) {
  const [id, select] = useState('');
  const pages = pageMaterials(snapshots);
  const page = pages.find(s => s.id === id) ?? pages[0];
  if (!page) return null;
  return <details className="scope"><summary>Снимки страниц · {pages.length}</summary>
    <Stack gap="xs" style={{overflowWrap:'anywhere'}}>
      <NativeSelect label="Сохранённая страница" value={page.id} onChange={e => select(e.target.value)} data={pages.map(s => ({value:s.id,label:s.title}))} />
      <b>{page.title}</b><small>{page.reference}</small><div className="pre">{page.text}</div>
      {insert && <Group><Button variant="light" onClick={() => insert(`${page.title} · ${page.reference}`)}>Добавить ссылку в ТЗ</Button></Group>}
    </Stack>
  </details>;
}
