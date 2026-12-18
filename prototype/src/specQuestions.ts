import type { Project } from './project';

type Question = Project['questions'][number];
export const questionLine = (q: Question, i: number) =>
  `Q-${i + 1}. ${q.text} — ${q.closed ? q.answer : 'Открыт'}`;

export function checkQuestions({ spec, questions }: Pick<Project, 'spec' | 'questions'>) {
  const heading = /^(#{1,6})[ \t]+(?:\d+\.?[ \t]+)?(?:Решения и вопросы|Открытые вопросы(?: и решения)?|Вопросы и решения)[ \t]*$/im.exec(spec);
  const start = heading ? heading.index + heading[0].length : spec.length;
  const tail = spec.slice(start);
  const next = heading ? tail.search(new RegExp(`^#{1,${heading[1].length}}[ \\t]`, 'm')) : -1;
  const section = next < 0 ? tail : tail.slice(0, next);
  const ids = new Set<number>();
  const legacy = new Map<string, number>();
  for (const line of section.split(/\r?\n/)) {
    const entry = /^\s*(?:\||[-*])?\s*Q-(\d+)(?:[.:]|\s|\|)/i.exec(line);
    if (entry) ids.add(Number(entry[1]));
    else if (line.endsWith(' — Открыт')) legacy.set(line, (legacy.get(line) ?? 0) + 1);
  }
  const missing: number[] = [];
  let total = 0;
  questions.forEach((q, i) => {
    if (q.closed) return;
    total++;
    if (ids.has(i + 1)) return;
    const old = `${q.text} — Открыт`;
    const count = legacy.get(old) ?? 0;
    if (count) legacy.set(old, count - 1);
    else missing.push(i);
  });
  function insert(i: number) {
    if (!missing.includes(i)) return spec;
    const end = start + section.trimEnd().length;
    const title = heading ? '' : '## Решения и вопросы\n';
    return spec.slice(0, end) + '\n\n' + title + '- ' + questionLine(questions[i], i) + spec.slice(end);
  }
  return { total, missing, insert };
}
