export type Fragment = { url: string; start: number; end: number };
export type Snapshot = {
  kind: 'Клиент' | 'Конкурент'; path: string; captured: string;
  text: string; digest: string; pages: Fragment[];
};

export const linesOf = (text: string) => text.split(/\r\n?|\n/);

export function detectPages(lines: string[]): Fragment[] {
  const pages: Fragment[] = [];
  lines.forEach((line, i) => {
    const match = /^URL:\s*(https?:\/\/\S+)\s*$/i.exec(line);
    if (!match) return;
    const previous = pages.at(-1);
    let header = i - 1;
    while (header >= 0 && !lines[header].trim()) header--;
    const start = /^##\s/.test(lines[header] ?? '') ? header : i;
    let end = start;
    while (end > 0 && /^(?:---)?$/.test(lines[end - 1].trim())) end--;
    if (previous) previous.end = end;
    pages.push({ url: match[1], start: start + 1, end: lines.length });
  });
  return pages.length ? pages : [{url: '', start: 1, end: lines.length}];
}

export function fragmentError(lines: string[], pages: Fragment[]) {
  const seen = new Set<string>();
  for (const {url, start, end} of pages) {
    if (!/^https?:\/\/\S+$/.test(url) || url.length > 2000 || !URL.canParse(url)) return 'Укажите полный адрес страницы с http или https.';
    if (seen.has(url)) return `Адрес повторяется — ${url}`;
    seen.add(url);
    if (!Number.isInteger(start) || !Number.isInteger(end) || start < 1 || end < start || end > lines.length)
      return `Проверьте диапазон строк для ${url}`;
    if (!lines.slice(start - 1, end).some(line => line.trim() && !/^(?:URL:|## |---)/i.test(line.trim()))) return `Пустой фрагмент — ${url}`;
  }
  return '';
}

export function pageMaterials(snapshots: Snapshot[] = []) {
  return snapshots.flatMap((snapshot, i) => {
    const lines = linesOf(snapshot.text);
    return snapshot.pages.map(({url, start, end}, j) => ({
      id: `page-${i + 1}-${j + 1}-${snapshot.digest}`,
      title: `${snapshot.kind} · ${url} · № ${i + 1} · ${snapshot.digest.slice(0, 12)}`,
      kind: snapshot.kind, text: lines.slice(start - 1, end).join('\n'),
      reference: `${snapshot.path} · строки ${start}–${end} · ${snapshot.captured} · SHA-256 ${snapshot.digest}`,
    }));
  });
}
