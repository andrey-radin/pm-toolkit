import type { ScopeDecision } from './scope';
import type { AcceptanceCheck } from './acceptance';
import type { Snapshot } from './snapshots';
import type { TrackerTask } from './tracker';

export const phases = [
  'Источники',
  'Аудит сайта',
  'Конкуренты',
  'Требования',
  'Анализ пробелов',
  'Уточнения',
  'Структура сайта',
  'Сборка ТЗ',
  'Экспорт',
];
export const gates = [
  'Материалы проверены',
  '',
  'Обзор конкурентов принят',
  '',
  'Вопросы подготовлены',
  '',
  'Структура утверждена',
  '',
  'ТЗ принято клиентом',
];
export const kinds = [
  'Документ клиента',
  'Письмо',
  'Встреча',
  'Расшифровка',
  'Изменение контента',
  'Код',
  'Админка',
];
export type Source = {
  id?: string;
  kind: string;
  title: string;
  text: string;
  file?: File;
  fileId?: string;
  extraction?: { method: string; pages: number; extracted: number; warnings: string[] } | null;
  fileName?: string;
  mimeType?: string;
  size?: number;
  sha256?: string;
  recordedAt?: string;
  occurredAt?: string;
};
export type Role = 'design' | 'dev';
export type Reply = { hours: number; version: number; decision?: 'accept' | 'reject'; reason?: string };
export type Row = {
  reservePercent?: Partial<Record<Role, number>>;
  independent?: boolean;
  id: string;
  sourceId?: string;
  sourceTitle?: string;
  answers?: Partial<Record<Role, Reply>>;
  page: string;
  feature: string;
  design: number;
  dev: number;
  reply?: number;
  included: boolean;
};
export type Chapter = {
  name: string;
  role: string;
  text: string;
  screen: string;
  shot: string;
  pending: boolean;
};
export const row = (page: string, feature: string, design = 0, dev = 0): Row => ({
  id: crypto.randomUUID(),
  page,
  feature,
  design,
  dev,
  included: true,
});
export const chapter = (name: string, text = '', screen = '', role = 'Редактор'): Chapter => ({
  name,
  text,
  screen,
  role,
  shot: screen ? 'v1.0' : '',
  pending: false,
});
export const question = (text: string, origin = 'Менеджер') => ({ text, origin, answer: '', closed: false });
export type TeamRole = Role | 'manager';
export type Availability = (number | null)[];
export type Settings = {
  reservePercent: number;
  styleRow?: string;
  conceptWait: 'both' | 'dev' | 'parallel';
  conceptDays: number;
  pageDays: number;
  management: number; terms: string; start: string; vatRate: number;
} & Partial<Record<`${TeamRole}Week`, Availability> & Record<`${TeamRole}Day`, number>>;
export const defaults: Settings = {
  reservePercent: 10, management: 0, terms: '', start: '', conceptWait: 'both', conceptDays: 5, pageDays: 0, vatRate: 5,
};
export type Assignment = { page: string; start: number; end: number } & (
  | { role: Role; person: number; hours: number }
  | { role: 'review'; concept: boolean; wait: number }
);
export type Offer = {
  assignments?: Assignment[];
  rows: Row[]; rate: number; amount: number; vat?: number; amountWithVat?: number; hours: number;
  plannedHours?: number; minimum?: number;
  name?: string; approvedAt?: string; managementHours?: number; days?: number;
  finish?: string; settings?: typeof defaults; warnings?: string[];
};
export type ClientChoice = {
  sourceId?: string;
  selected: number; answer: string; basis: string; impact: string; recorded: string;
  clause: string; wording: string; version: number; row: number;
};
export type DecisionCard = {
  question: number; options: string[]; recommended: number | null; history: ClientChoice[];
};
export type CodeEvidence = {
  repo: string; digest: string; excerpt: string; wording: string;
  stand: string; build: string; observation: string;
  id: string; claim: string; requirement: string; ref: string; path: string;
  start: number; end: number; finding: 'supports' | 'not_found' | 'not_checked'; note: string;
};
export function empty(name: string) {
  return {
    id: '',
    revision: 0,
    createdAt: '',
    updatedAt: '',
    name,
    site: '',
    visual: '',
    logic: '',
    sources: [] as Source[],
    snapshots: [] as Snapshot[],
    questions: [] as ReturnType<typeof question>[],
    decisions: [] as DecisionCard[],
    codeEvidence: [] as CodeEvidence[],
    req: [] as string[],
    approved: [] as number[],
    reports: {} as Record<number, string>,
    review: '',
    spec: '',
    appendix: '',
    checks: [] as AcceptanceCheck[],
    scopeVersion: 0,
    scopeReviews: {} as Record<number, Record<string, ScopeDecision>>,
    stale: false,
    rows: [] as Row[],
    rate: 1500,
    versions: [] as Offer[],
    tasks: [] as TrackerTask[],
    offerSettings: { ...defaults },
    chapters: [] as Chapter[],
    mode: 'Код',
    repo: '',
    base: '',
    head: '',
    stand: '',
    build: '',
    history: [] as { chapters: Chapter[]; version: string }[],
    changes: [] as string[],
    log: [] as string[],
  };
}
export type Project = ReturnType<typeof empty>;
export type Props = { p: Project; change: (values: Partial<Project>) => void; go: (screen: string) => void };
export type PersistedProject = Project & {
  id: string;
  revision: number;
  createdAt: string;
  updatedAt: string;
};
export const urls = (text: string) =>
  text
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean);
export const openCount = (p: Project) => p.questions.filter((q) => !q.closed).length;
export const plural = (n: number, one: string, few: string, many: string) => {
  const mod10 = n % 10;
  const mod100 = n % 100;
  const word = mod10 === 1 && mod100 !== 11 ? one : mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14) ? few : many;
  return `${n} ${word}`;
};
export const screenLabel = (page: string): string =>
  ({ Документы: 'Материалы', 'Входные данные': 'Добавить материал', Экспертиза: 'Проверка требований', Снимки: 'Скриншоты руководства' }[page] ?? page);
export function sample() {
  const p = empty('Маяк · Интернет-магазин');
  p.site = 'https://mayak.example';
  p.visual = 'https://forma.example\nhttps://line.example';
  p.logic = 'https://market.example\nhttps://store.example';
  p.sources = [
    {
      kind: kinds[0],
      title: 'Бриф на обновление магазина',
      text: 'Покупатель ищет по артикулу и названию. В каталоге нужны фильтры и избранное.',
    },
    {
      kind: kinds[1],
      title: 'Письмо о поиске',
      text: 'Учитывать артикулы с дефисами и без. Показывать похожие товары.',
    },
    {
      kind: kinds[2],
      title: 'Встреча по админке',
      text: 'Редактор меняет карточку товара. Публикация доступна только администратору.',
    },
  ];
  p.questions = [
    'Искать артикул с пробелами?',
    'Какие фильтры обязательны?',
    'Нужен ли поиск по синонимам?',
    'Что показывать при пустой выдаче?',
    'Кто готовит описания?',
    'Нужен ли гостевой заказ?',
    'Какие способы доставки доступны?',
    'Избранное доступно до входа?',
    'Как часто обновляются остатки?',
    'Нужна ли инструкция для покупателя?',
  ].map((q, i) => question(q, i < 4 ? 'Анализ каталога' : 'Бриф'));
  p.questions.push({ ...question('Кто публикует товар?', 'Встреча'), answer: 'Администратор', closed: true });
  p.req = [
    'Поиск товара по артикулу и названию',
    'Фильтрация каталога',
    'Добавление товара в избранное',
    'Редактирование карточки',
    'Публикация администратором',
    'Оформление заказа',
    'Просмотр истории заказов',
  ];
  p.rows = [
    row('Главная', 'Баннер и подборки', 6, 8),
    row('Каталог', 'Фильтры', 5, 12),
    row('Каталог', 'Поиск по артикулу', 4, 12),
    row('Карточка товара', 'Галерея', 4, 6),
    row('Корзина', 'Оформление заказа', 6, 16),
    row('Админка', 'Редактор карточки товара', 3, 8),
    row('Общие работы', 'Тестирование', 0, 10),
  ];
  p.rows[2].reply = 16;
  p.approved = [0, 2];
  p.reports = {
    0: 'Подготовлены бриф, письмо и итоги встречи.',
    1: 'В текущем каталоге поиск работает по названию. В карточке товара есть артикул.',
    2: 'Визуальные ориентиры — сетка карточек и галерея. Для логики сравнить фильтры и быстрый поиск.',
    3: 'Проверить сценарии поиска, покупки и публикации.',
    4: 'В брифе не определены правила обработки артикулов и роли пользователей.',
  };
  p.chapters = [
    chapter('Вход и роли', 'Войдите в панель управления. Проверьте роль в меню профиля.', 'Профиль'),
    chapter('Каталог товаров', 'Откройте «Каталог». Найдите товар по названию.', 'Список товаров'),
    chapter('Карточка товара', 'Откройте карточку товара. Измените название и сохраните.', 'Форма товара'),
    chapter('Публикация', 'Откройте черновик и нажмите «Опубликовать».', 'Черновик', 'Администратор'),
    chapter('Заказы', 'Выберите заказ и проверьте состав.', 'Карточка заказа', 'Администратор'),
  ];
  p.history = [{ version: '1.0', chapters: p.chapters }];
  p.repo = 'https://gitlab.example/mayak';
  p.base = 'v1.0';
  p.head = 'v1.1';
  p.stand = 'https://demo.mayak.example/admin';
  const b = empty('Север · Клиника');
  b.questions = [question('Кто подтверждает запись?'), question('Когда удаляются отменённые записи?')];
  b.sources = [{ kind: 'Бриф', title: 'Запись на приём', text: 'Нужно перенести запись на другую дату.' }];
  return [p, b, empty('Флора · Корпоративный сайт')];
}
export function download(name: string, text: string) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['\ufeff', text], { type: 'text/plain;charset=utf-8' }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
