import type { Project } from './project';

export type ScopeDecision = {
  text: string;
  rows: number[];
  status: 'pending' | 'matched' | 'changed' | 'outside';
  reason: string;
};

// Номера строк принадлежат неизменяемой редакции, а не текущему порядку сметы.
export function compareScope(p: Pick<Project, 'versions' | 'scopeVersion' | 'scopeReviews' | 'spec'>) {
  const version = p.scopeVersion;
  const offer = p.versions[version - 1];
  if (!offer?.approvedAt) return null;
  const reviews = p.scopeReviews?.[version] ?? {};
  const { clauses, duplicates, unnumbered } = readClauses(p.spec);
  const works = offer.rows.map((row, index) => ({ row, index })).filter(w => w.row.included !== false);
  const valid = new Set(works.map(w => w.index));
  const linked = new Set<number>();
  const items = Array.from(clauses, ([id, text]) => {
    const saved = reviews[id];
    const stale = !!saved && saved.text !== text;
    const invalid = duplicates.has(id) || !text;
    const rows = saved?.rows.filter(n => valid.has(n)) ?? [];
    if (!stale && !invalid) rows.forEach(n => linked.add(n));
    const confirmed = !invalid && !stale && saved?.status === 'matched' && rows.length > 0;
    return { id, text, saved, rows, stale, invalid, confirmed };
  });
  const removed = Object.keys(reviews).filter(id => !clauses.has(id));
  const missing = works.filter(w => !linked.has(w.index));
  return { offer, items, works, missing, removed, reviews, unnumbered };
}

export function readClauses(spec: string) {
  const clauses = new Map<string, string>();
  const duplicates = new Set<string>();
  const unnumbered: string[] = [];
  let inRequirements = false;
  for (const line of spec.split(/\r?\n/)) {
    if (/^#+\s/.test(line)) inRequirements = /^#+\s+(?:\d+\.?\s+)?(?:функциональные\s+)?требования\s*$/i.test(line);
    const match = /^\s*(?:[-*|]\s*)?(N?FR-\d+)(?:[.:|\s]+(.*))?$/i.exec(line);
    if (!match) {
      if (inRequirements && line.trim() && !line.startsWith('#')) unnumbered.push(line.trim());
      continue;
    }
    const id = match[1].toUpperCase();
    if (clauses.has(id)) duplicates.add(id);
    clauses.set(id, match[2]?.trim() ?? '');
  }
  return { clauses, duplicates, unnumbered };
}
