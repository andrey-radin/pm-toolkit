import type { CodeEvidence, Project } from './project';
import type { readClauses } from './scope';

export const result = { supports: 'Подтверждено кодом', not_found: 'Не найдено в коде', not_checked: 'Не проверено' };
type RecordView = CodeEvidence & { status: string; current: boolean };
type Clauses = ReturnType<typeof readClauses>;

export function evidenceRecords(p: Project, { clauses, duplicates }: Clauses): RecordView[] {
  return (p.codeEvidence ?? []).map(e => {
    const sameRepo = e.repo === p.repo.trim();
    const before = sameRepo && e.ref === p.base.trim();
    const after = sameRepo && e.ref === p.head.trim();
    const version = before ? 'Было' : after ? 'Стало' : 'Прежняя версия';
    const stale = e.requirement && (duplicates.has(e.requirement) || !e.wording || clauses.get(e.requirement) !== e.wording);
    return { ...e, status: version + (stale ? ' · Перепроверить пункт ТЗ' : ''),
      current: after && !before && !stale && e.finding !== 'not_checked' };
  });
}

function evidenceText(e: RecordView) {
  return [
    `### ${e.status} · ${e.ref} · ${result[e.finding]}`,
    `Утверждение для проверки — ${e.claim}`,
    `Основание — [${e.repo} ${e.ref} ${e.path}:${e.start}-${e.end}]`,
    `Ожидаемое поведение при проверке — ${e.wording || 'не указано'}`,
    `Проверенные строки\n\n    ${e.excerpt.replaceAll('\n', '\n    ')}`,
    `SHA-256: ${e.digest}`, e.note,
    e.observation ? `Наблюдение на ${e.stand} (${e.build}) — ${e.observation}` : 'Наблюдение на стенде не записано.',
  ].join('\n\n');
}

export function projectReport(p: Project, { clauses, duplicates }: Clauses, records: RecordView[]) {
  const decisions = (p.decisions ?? []).map((card, i) => {
    const last = card.history.at(-1);
    const question = p.questions[card.question];
    const material = last?.sourceId && p.sources.find(s => s.id === last.sourceId);
    const option = (n: number) => `${String.fromCharCode(65 + n)} · ${card.options[n]}`;
    const lines = [
      `### DEC-${String(i + 1).padStart(3, '0')} · Q-${card.question + 1} · ${question.text}`,
      `Рекомендация команды — ${card.recommended == null ? 'нет' : option(card.recommended)}`,
    ];
    if (!last) lines.push('Выбор клиента не зафиксирован.');
    else {
      if (last.answer !== question.answer) lines.push('**Перепроверить выбор — изменился ответ.**');
      if (last.clause && (duplicates.has(last.clause) || !last.wording || clauses.get(last.clause) !== last.wording))
        lines.push(`**Перепроверить выбор — изменился пункт ${last.clause}.**`, `При выборе — ${last.wording}`);
      lines.push(`Выбор клиента — ${option(last.selected)} (${last.recorded})`, `Ответ при выборе — ${last.answer}`,
        `Основание выбора — ${last.basis}`, material
          ? `Материал — ${material.kind} «${material.title}» · ${material.id} · ${material.occurredAt || material.recordedAt || ''}`
          : '**Требуется проверка — материал решения не привязан.**');
      if (last.version) lines.push(`Согласованная смета № ${last.version} · строка ${last.row + 1}`);
      if (last.impact) lines.push(`Влияние — ${last.impact}`);
    }
    return { id: last?.clause || '', text: lines.join('\n\n') };
  });
  const sections = new Set([...clauses.keys(), ...decisions.map(d => d.id), ...records.map(e => e.requirement)]);
  const output = [`# Проектное решение · ${p.name}`, records.some(e => e.current)
    ? 'Черновик для сверки с разработчиком' : 'Описание требований · реализация требует проверки'];
  for (const id of sections) {
    const choices = decisions.filter(d => d.id === id);
    const evidence = records.filter(e => e.requirement === id);
    if (!id) {
      if (choices.length) output.push('## Решения без привязки к ТЗ', ...choices.map(d => d.text));
      if (evidence.length) output.push('## Свидетельства без привязки к ТЗ', ...evidence.map(evidenceText));
      continue;
    }
    output.push(`## ${id} · ${duplicates.has(id) ? 'Номер повторяется, нужна сверка' : clauses.get(id) || 'Пункт отсутствует или пуст'}`);
    if (!choices.length) output.push('Решение клиента не привязано. Требуется проверка.');
    output.push(...choices.map(d => d.text));
    if (!evidence.some(e => e.current)) output.push('Описание требований · нет актуальной проверки кода для версии «Стало».');
    output.push(...evidence.map(evidenceText));
  }
  return output.join('\n\n');
}
