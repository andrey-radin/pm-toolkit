import { useEffect, useRef, useState } from 'react';
import { Project, screenLabel } from './project';

type Hit = { screen: string; type: string; title: string; text: string; key: string };

const order = ['Вопрос', 'Работа', 'Материал', 'Требование', 'Глава', 'Критерий', 'Решение', 'Задача', 'Снимок', 'Изменение', 'Проект'];

export function Search({ p, go }: { p: Project; go: (page: string) => void }) {
  const [query, setQuery] = useState('');
  const box = useRef<HTMLDivElement>(null);
  const q = query.trim().toLowerCase();
  useEffect(() => {
    if (!query) return;
    const onDown = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setQuery('');
    };
    document.addEventListener('pointerdown', onDown);
    return () => document.removeEventListener('pointerdown', onDown);
  }, [query]);
  const hits: Hit[] =
    q.length < 2
      ? []
      : ([
          ...p.sources.map((s, i) => ({ screen: 'Документы', type: 'Материал', title: s.title, text: s.text, key: `s${i}` })),
          ...p.questions.map((x, i) => ({ screen: 'Вопросы', type: 'Вопрос', title: x.text, text: x.answer, key: `q${i}` })),
          ...(p.decisions ?? []).map((d, i) => ({ screen: 'Решения', type: 'Решение', title: p.questions[d.question]?.text ?? `Вопрос ${d.question + 1}`, text: d.options.join(' · '), key: `d${i}` })),
          ...p.req.map((r, i) => ({ screen: 'Требования', type: 'Требование', title: r, text: '', key: `r${i}` })),
          ...p.chapters.map((c, i) => ({ screen: 'Руководство', type: 'Глава', title: c.name, text: c.text, key: `c${i}` })),
          ...p.rows.map((r, i) => ({ screen: 'Смета', type: 'Работа', title: `${r.page} · ${r.feature}`, text: '', key: `e${i}` })),
          ...(p.checks ?? []).map((c, i) => ({ screen: 'Приёмка', type: 'Критерий', title: `${c.key} · ${c.criterion}`, text: c.wording, key: `a${i}` })),
          ...(p.snapshots ?? []).map((s, i) => ({ screen: 'Документы', type: 'Снимок', title: s.path || s.kind, text: s.text, key: `p${i}` })),
          ...(p.tasks ?? []).map((t, i) => ({ screen: 'Смета', type: 'Задача', title: `${t.number} · ${t.scope}`, text: `${t.decision} ${t.acceptance}`, key: `t${i}` })),
          ...p.changes.map((c, i) => ({ screen: 'Изменения', type: 'Изменение', title: c.split('\n')[0].slice(0, 90), text: c, key: `h${i}` })),
          ...(p.codeEvidence ?? []).map((c, i) => ({ screen: 'Изменения', type: 'Изменение', title: c.claim, text: `${c.path} ${c.note}`, key: `k${i}` })),
          { screen: 'Документы', type: 'Проект', title: p.name, text: [p.site, p.visual, p.logic].join(' '), key: 'meta' },
        ] as Hit[])
        .filter(h => `${h.title} ${h.text}`.toLowerCase().includes(q))
        .sort((a, b) => order.indexOf(a.type) - order.indexOf(b.type))
        .slice(0, 8);
  return (
    <div className="search" role="search" aria-label="Поиск по проекту" ref={box}
      onKeyDown={e => { if (e.key === 'Escape') setQuery(''); }}>
      <input
        aria-label="Поиск по проекту"
        aria-expanded={q.length >= 2}
        aria-controls="project-search-results"
        placeholder="Найти материал, вопрос, требование…"
        value={query}
        onChange={e => setQuery(e.target.value)}
        onKeyDown={e => {
          if (e.key === 'Enter' && hits[0]) {
            go(hits[0].screen);
            setQuery('');
          }
        }}
      />
      {q.length >= 2 && (
        <div className="search-results" id="project-search-results" aria-label="Результаты поиска">
          {hits.length ? (
            hits.map(h => (
              <button key={h.key} onClick={() => { go(h.screen); setQuery(''); }}>
                <small>{h.type} · {screenLabel(h.screen)}</small>
                <b>{h.title}</b>
                {h.text && <span>{h.text.slice(0, 110)}</span>}
              </button>
            ))
          ) : (
            <p>Ничего не найдено.</p>
          )}
        </div>
      )}
    </div>
  );
}
