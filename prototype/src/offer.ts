import writeExcelFile from 'write-excel-file/browser';
import { defaults, type Assignment, type Offer, type Project, type Role, type Row, type Settings, type TeamRole } from './project';
import { vatAmounts, vatDefault, vatRate } from './vat';

export const rub = (n: number) => n.toLocaleString('ru-RU', { maximumFractionDigits: 2 }) + ' ₽';
export const roles = { design: 'Дизайн', dev: 'Разработка' };
export const roleKeys = Object.keys(roles) as Role[];

export function planned(r: Row, role: Role) {
  const answer = r.answers?.[role];
  if (answer?.decision === 'accept') return answer.hours;
  // В редакциях первой версии приложения ответ уже входил в сумму.
  return role === 'dev' ? r.reply ?? r.dev : r.design;
}
const units = (n: number) => Math.round(n * 100);

export function taskBudgets(offer: Offer) {
  const projectPercent = offer.settings?.reservePercent;
  if (projectPercent == null) return [];
  return offer.rows.flatMap(row => roleKeys.flatMap(role => {
    const total = units(planned(row, role));
    if (!total) return [];
    const percent = row.reservePercent?.[role] ?? projectPercent;
    const reserve = Math.min(total - 1, Math.round(total * units(percent) / 10000));
    const first = Math.ceil(reserve / 2);
    return [{ row, role, percent, total: total / 100, initial: (total - reserve) / 100,
      first: first / 100, second: (reserve - first) / 100 }];
  }));
}

export const hoursText = (hours: number) => `${hours.toLocaleString('ru-RU')} ч`;

export function teamBrief(offer: Offer, version: number) {
  return [`# ${offer.name} · Смета № ${version}`, ...taskBudgets(offer).map(task => [
    `## ${roles[task.role]} · ${task.row.page} / ${task.row.feature}`,
    `На первую сдачу — ${hoursText(task.initial)}. Если этого времени не хватит, предупредите менеджера до исчерпания лимита.`,
    `Правки по обратной связи клиента — ${hoursText(task.first)} на первую итерацию и ${hoursText(task.second)} на вторую.`,
    `Общий бюджет с правками — ${hoursText(task.total)}.`,
  ].join('\n'))].join('\n\n');
}

const revisionTerms = 'В оценку включены две итерации правок в рамках согласованного объёма работ.';
export const sum = (r: Row) => (units(planned(r, 'design')) + units(planned(r, 'dev'))) / 100;
export const cost = (hours: number, rate: number) => Math.round(units(hours) * units(rate) / 100) / 100;
export const bill = (hours: number, minimum = 0) => hours > 0 ? Math.max(hours, minimum) : 0;
export const teamRoles = ['design', 'dev'] as const;
export const specialist = { design: 'Дизайнер', dev: 'Разработчик', manager: 'Менеджер' };

export function availability(settings: Settings, role: TeamRole) {
  const daily = settings[`${role}Day`];
  return settings[`${role}Week`] ?? [daily == null ? null : units(daily) * 5 / 100];
}

export function capacity(settings: Settings, role: TeamRole) {
  const people = availability(settings, role);
  if (people.some(h => h == null)) return null;
  return people.reduce<number>((s, h) => s + units(h ?? 0), 0) / 100;
}

function finishDate(start: string, days: number) {
  if (!start || !days) return '';
  const date = new Date(`${start}T00:00:00Z`);
  const weekday = date.getUTCDay();
  if (weekday === 0 || weekday === 6) date.setUTCDate(date.getUTCDate() + (weekday ? 2 : 1));
  const weekends = Math.floor((date.getUTCDay() + days - 2) / 5);
  date.setUTCDate(date.getUTCDate() + days - 1 + 2 * weekends);
  return Number.isFinite(date.getTime()) ? date.toISOString().split('T')[0] : '';
}

export function pageGroups(rows: Row[], selected?: string) {
  const groups = new Map<string, { id: string; page: string; design: number; dev: number }>();
  for (const row of rows) {
    const label = row.independent ? `${row.page} / ${row.feature}` : row.page;
    const key = label.trim().toLowerCase().replace(/\s+/g, ' ');
    const group = groups.get(key) ?? { id: row.id, page: label, design: 0, dev: 0 };
    if (row.id === selected) group.id = row.id;
    for (const role of roleKeys) group[role] += units(planned(row, role));
    groups.set(key, group);
  }
  return [...groups.values()];
}

export function defaultPage(designs: { page: string; id: string }[]) {
  return designs.find(p => /^главная(?:\s|$)/iu.test(p.page.trim())) ?? designs[0];
}

export function participant(a: Assignment) {
  if (a.role !== 'review') return `${specialist[a.role]} ${a.person}`;
  if (!a.wait) return 'Передача клиенту';
  return a.concept ? 'Согласование концепции' : 'Согласование макета';
}

export const waitModes = {
  both: 'Дизайн остальных страниц и вёрстка ждут согласования',
  dev: 'Дизайн продолжается, вёрстка ждёт согласования',
  parallel: 'Дизайн и вёрстка продолжаются параллельно с согласованием',
};

// Время измеряется в рабочих днях. Округляем только при выводе границ дня.
function planPages(rows: Row[], settings: Settings) {
  const pages = pageGroups(rows, settings.styleRow);
  const designs = pages.filter(p => p.design);
  const base = settings.styleRow === 'ready' ? undefined :
    designs.find(p => p.id === settings.styleRow) ?? defaultPage(designs);
  const assignments: Assignment[] = [];
  const ready = new Map<string, number>();
  let stylesReady = 0;
  let developmentReady = 0;
  let finish = 0;
  for (const role of roleKeys) {
    const team = availability(settings, role).map((hours, index) => ({
      person: index + 1, weekly: units(hours ?? 0), free: 0,
    })).filter(worker => worker.weekly > 0);
    const release = (page: typeof pages[number]) => role === 'design'
      ? (page === base ? 0 : stylesReady) : Math.max(developmentReady, ready.get(page.id) ?? 0);
    const jobs = pages.filter(page => page[role]).sort((a, b) => {
      if (role === 'design' && (a === base || b === base)) return a === base ? -1 : 1;
      return release(a) - release(b) || b[role] - a[role];
    });
    for (const page of jobs) {
      const earliest = release(page);
      const completion = (worker: typeof team[number]) =>
        Math.max(earliest, worker.free) + page[role] * 5 / worker.weekly;
      const worker = team.reduce((best, next) => completion(next) < completion(best) ||
        (completion(next) === completion(best) && next.free < best.free) ? next : best);
      const start = Math.max(earliest, worker.free);
      worker.free = completion(worker);
      finish = Math.max(finish, worker.free);
      assignments.push({ role, person: worker.person, page: page.page, hours: page[role] / 100,
        start: Math.floor(start + 1e-9) + 1, end: Math.ceil(worker.free - 1e-9) });
      if (role === 'design') {
        const concept = page === base;
        const wait = concept ? settings.conceptDays : settings.pageDays;
        const sent = Math.ceil(worker.free - 1e-9);
        // Полные дни на ответ считаются со следующего рабочего дня после передачи.
        const reviewed = wait ? sent + wait : worker.free;
        assignments.push({ role: 'review', page: page.page, concept, wait,
          start: wait ? sent + 1 : sent, end: sent + wait });
        if (concept) {
          stylesReady = settings.conceptWait === 'both' ? reviewed : worker.free;
          developmentReady = settings.conceptWait === 'parallel' ? worker.free : reviewed;
        }
        ready.set(page.id, concept ? developmentReady : reviewed);
        finish = Math.max(finish, reviewed);
      }
    }
  }
  return { assignments: assignments.sort((a, b) => a.start - b.start), days: Math.ceil(finish - 1e-9) };
}

export function calculate(p: Project): Offer {
  const rows = p.rows.filter(r => r.included);
  const settings = { ...defaults, ...p.offerSettings };
  const total = (role: Role) => rows.reduce((s, r) => s + units(planned(r, role)), 0);
  const design = total('design');
  const dev = total('dev');
  const management = Math.round((design + dev) * units(settings.management) / 10000);
  const managementHours = management / 100;
  const plannedHours = (design + dev + management) / 100;
  const minimum = 0.25;
  const billed = [...rows.map(sum), managementHours].map(h => bill(h, minimum));
  const hours = billed.reduce((s, h) => s + units(h), 0) / 100;
  const amount = billed.reduce((s, h) => s + units(cost(h, p.rate)), 0) / 100;
  const vat = vatAmounts(amount, settings.vatRate);
  const warnings: string[] = [];
  const workload = { design, dev };
  let days: number | undefined = 0;
  for (const role of teamRoles) {
    if (!workload[role]) continue;
    const weekly = capacity(settings, role);
    if (!weekly) {
      warnings.push(`${specialist[role]} — уточните доступность для расчёта срока`);
      days = undefined;
    }
  }
  let assignments: Assignment[] | undefined;
  if (days !== undefined) {
    const plan = planPages(rows, settings);
    assignments = plan.assignments;
    days = Math.max(days, plan.days);
  }
  const labels = rows.map(r => `${r.page} ${r.feature}`.trim().toLowerCase().replace(/\s+/g, ' '));
  if (rows.length && !labels.some(s => /тестир|проверка качества|\bqa\b/.test(s))) warnings.push('Нет тестирования');
  if (labels.filter(s => /\b404\b/.test(s)).length > 1) warnings.push('Возможный дубль страницы 404');
  const seen = new Set<string>();
  labels.forEach((label, i) => {
    if (label && seen.has(label)) warnings.push(`Повтор работы в строке ${i + 1} — ${label}`);
    seen.add(label);
    if (!sum(rows[i])) warnings.push(`Нет часов — ${label || i + 1}`);
  });
  return { name: p.name, rows, rate: p.rate, hours, amount, vat: vat.vat, amountWithVat: vat.gross, plannedHours, minimum,
    settings, managementHours, days, assignments, finish: finishDate(settings.start, days ?? 0), warnings };
}

export function schedule(v: Offer) {
  if (v.days === undefined) return 'Срок не указан';
  return `${v.days} раб. дн.` + (v.finish ? ` · ${v.settings?.start} — ${v.finish}` : '');
}

function approvalTerms(v: Offer) {
  const s = v.settings;
  if (s?.conceptDays == null) return [];
  const designs = pageGroups(v.rows, s.styleRow).filter(p => p.design);
  if (!designs.length) return [];
  const base = s.styleRow === 'ready' ? undefined : designs.find(p => p.id === s.styleRow) ?? defaultPage(designs);
  const terms: string[] = [];
  if (base && s.conceptDays) {
    terms.push(`Концепция «${base.page}» — ${s.conceptDays} раб. дн. на согласование. ${waitModes[s.conceptWait]}.`);
  }
  if (designs.length > (base ? 1 : 0)) {
    terms.push(`Макеты передаются по мере готовности. ${s.pageDays
      ? `На согласование каждого перед вёрсткой заложено ${s.pageDays} раб. дн.`
      : 'Вёрстка может начаться сразу после передачи макета.'}`);
  }
  return terms;
}

export function proposal(v: Offer, number: number) {
  const description = (h: number) => bill(h, v.minimum) === h ? `${h} ч` : `${h} ч, к оплате ${bill(h, v.minimum)} ч`;
  const percent = vatRate(v.settings?.vatRate ?? vatDefault);
  const vat = vatAmounts(v.amount, percent);
  return [
    `Черновик КП № ${number} · ${v.name}`, '',
    ...v.rows.map(r => `${r.page} — ${r.feature}, ${description(sum(r))}`),
    ...(v.settings?.reservePercent != null ? [revisionTerms] : []),
    `Управление — ${description(v.managementHours ?? 0)}`,
    ...(v.minimum ? [`Минимум за работу ${v.minimum} ч. План ${v.plannedHours} ч.`] : []),
    `Ставка ${rub(v.rate)}/ч без НДС`,
    `Всего ${v.hours} ч · без НДС ${rub(vat.net)}`,
    `НДС ${percent}% · ${rub(vat.vat)}`,
    `С НДС · ${rub(vat.gross)}`,
    schedule(v), ...approvalTerms(v), v.settings?.terms || 'Условия оплаты требуют уточнения',
  ].join('\n');
}

export function workbook(v: Offer, number: number) {
  const s = v.settings;
  const manager = bill(v.managementHours ?? 0, v.minimum);
  const percent = vatRate(s?.vatRate ?? vatDefault);
  const vat = vatAmounts(v.amount, percent);
  const withVat = (net: number) => { const a = vatAmounts(net, percent); return [a.vat, a.gross]; };
  return writeExcelFile([
    [v.name, `Редакция № ${number}`, 'Ставка, ₽/ч без НДС', v.rate],
    ['НДС, %', percent],
    ['Раздел', 'Работа', 'Дизайн, ч', 'Разработка, ч', 'К оплате, ч', 'Без НДС, ₽', 'НДС, ₽', 'С НДС, ₽', 'Источник', 'ID работы', 'План, ч'],
    ...v.rows.map(r => {
      const net = cost(bill(sum(r), v.minimum), v.rate);
      return [r.page, r.feature, planned(r, 'design'), planned(r, 'dev'), bill(sum(r), v.minimum),
        net, ...withVat(net), r.sourceTitle, r.id, sum(r)];
    }),
    ['Управление', `${s?.management ?? 0}%`, null, null, manager, cost(manager, v.rate), ...withVat(cost(manager, v.rate)), null, null, v.managementHours ?? 0],
    ['Итого', null, null, null, v.hours, v.amount, vat.vat, vat.gross, null, null, v.plannedHours ?? v.hours],
    ['Срок', schedule(v)], ['Оплата', s?.terms],
    ...(s?.reservePercent != null ? [['Правки', revisionTerms]] : []),
    ...approvalTerms(v).map(term => ['Согласование', term]),
    ...(v.assignments?.length ? [['План по страницам', 'Участник или событие', 'Начало, день', 'Конец, день', 'Часы'],
      ...v.assignments.map(a => [a.page, participant(a), a.start, a.end, a.role === 'review' ? null : a.hours])] : []),
    ...((v.warnings ?? []).map(w => ['Проверить', w])),
  ], { columns: [25, 48, 16, 18, 14, 18, 14, 18, 32, 40, 14].map(width => ({ width })) }).toFile(`Смета-${number}.xlsx`);
}
