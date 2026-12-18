import type { readClauses } from './scope';

export const statuses = {
  clarify: 'Уточнить', blocked: 'Нет данных для проверки', ready: 'Готов к проверке',
  passed: 'Выполнено', failed: 'Не выполнено',
};
export type AcceptanceCheck = {
  key: string; wording: string; criterion: string;
  given: string; action: string; expected: string;
  status: keyof typeof statuses; evidence: string;
};

export function addCriterion(appendix: string, id: string, criterion: string) {
  const item = `- ${criterion.trim()}`;
  const eol = appendix.includes('\r\n') ? '\r\n' : '\n';
  const lines = appendix.split(/\r\n|\n/);
  const heading = (line: string) => /^(?:#+\s+)?(N?FR-\d+)\b/i.exec(line.trim());
  const target = id.trim().toUpperCase();
  const starts = lines.flatMap((line, i) => heading(line)?.[1].toUpperCase() === target ? [i] : []);
  if (starts.length > 1) return appendix;
  const start = starts[0] ?? -1;
  if (start < 0) return `${appendix.trimEnd()}${appendix.trim() ? eol + eol : ''}### ${target}${eol}${item}${eol}`;
  let end = lines.length;
  for (let i = start + 1; i < lines.length; i++) {
    if (heading(lines[i]) || lines[i].trim().startsWith('#')) { end = i; break; }
  }
  let insert = end;
  while (insert > start + 1 && !lines[insert - 1].trim()) insert--;
  lines.splice(insert, 0, item);
  return lines.join(eol);
}

export function acceptancePlan(source: ReturnType<typeof readClauses>, appendix: string, checks: AcceptanceCheck[]) {
  const titles = new Map<string, string>();
  const criteria = new Map<string, string[]>();
  const duplicates = new Set(source.duplicates);
  const unmatched: string[] = [];
  let id = '';
  for (const raw of appendix.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('>')) continue;
    const heading = /^(?:#+\s+)?(N?FR-\d+)\b[\s.:—–-]*(.*)$/i.exec(line);
    if (heading) {
      id = heading[1].toUpperCase();
      if (titles.has(id)) duplicates.add(id);
      titles.set(id, heading[2]);
      if (!criteria.has(id)) criteria.set(id, []);
    } else if (line.startsWith('#')) id = '';
    else if (id && /^[-*]\s+/.test(line)) criteria.get(id)!.push(line.slice(1).trim());
    else unmatched.push(line);
  }
  const saved = new Map(checks.map(check => [check.key, check]));
  const ids = new Set([...source.clauses.keys(), ...titles.keys()]);
  const rows = [...ids].flatMap(id => {
    const title = titles.get(id) ?? '';
    const spec = source.clauses.get(id);
    const wording = [spec, title].filter(Boolean).join('\n');
    const items = criteria.get(id) ?? [];
    const gap = duplicates.has(id) ? 'Повтор номера требования' : !wording ? 'Нет формулировки требования' :
      spec === undefined && source.clauses.size ? 'Нет пункта в текущем ТЗ' : !items.length ? 'Нет критерия' : '';
    return (items.length ? items : ['']).map((criterion, i) => {
      const key = `${id}:${i + 1}`;
      const previous = saved.get(key);
      saved.delete(key);
      const stale = !!previous && (previous.criterion !== criterion || previous.wording !== wording);
      const current = !gap && !stale ? previous : undefined;
      const formal = /^Дано:\s*(.+?);\s*Когда:\s*(.+?);\s*Тогда:\s*(.+)$/i.exec(criterion);
      const alternative = /(?:^|[\s(])(?:или|либо)(?=\s)/iu.test(criterion);
      const initial: AcceptanceCheck = current ?? {
        key, wording, criterion, given: formal && formal[1].length <= 4000 ? formal[1] : '',
        action: formal && formal[2].length <= 4000 ? formal[2] : '',
        expected: criterion.length <= 20000 ? formal?.[3] ?? criterion : '', status: 'clarify',
        evidence: alternative ? 'Уточнить, какой вариант согласован.' : '',
      };
      const label = gap || (stale ? 'Перепроверить' : current ? statuses[current.status] : alternative ? 'Уточнить вариант' : 'Не разобрано');
      return { id, key, gap, stale, previous, current, initial, label, alternative };
    });
  });
  return { rows, unmatched, removed: [...saved.values()], requirements: ids.size };
}
