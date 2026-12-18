import { useState } from 'react';
import { checkQuestions, questionLine } from './specQuestions';
import { DecisionSummary } from './Decisions';
import { ScopeReview } from './ScopeReview';
import { PageLibrary, SnapshotImport } from './PageSnapshots';
import { taskTotals } from './tracker';
import { roles } from './offer';
import { Button, Checkbox, Group, NativeSelect, Stack, Textarea, TextInput } from '@mantine/core';
import {
  Project,
  Props,
  Source,
  download,
  empty,
  gates,
  kinds,
  openCount,
  phases,
  question,
  screenLabel,
  urls,
} from './project';

export function ProjectForm({
  p,
  save,
}: {
  p?: Project;
  save: (project: Project, files: File[]) => void;
}) {
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        const value = (key: string) => String(data.get(key) || '').trim();
        const name = value('name');
        if (!name) return;
        const project = p ?? empty(name);
        const files = data.getAll('files').filter((file): file is File => file instanceof File && !!file.name);
        const added: Source[] = [];
        if (value('brief'))
          added.unshift({ kind: kinds[1], title: 'Обращение клиента', text: value('brief') });
        if (p)
          added.push(
            ...files.map((file) => ({
              kind: kinds[0],
              title: file.name.slice(0, 200),
              text: '',
              file,
            })),
          );
        save({
          ...project,
          name,
          site: value('site'),
          visual: value('visual'),
          logic: value('logic'),
          sources: [...project.sources, ...added],
        }, files);
        e.currentTarget.reset();
      }}
    >
      <Stack gap="sm">
        <TextInput required name="name" label="Название проекта" defaultValue={p?.name} pattern=".*\S.*" />
        <Textarea name="brief" label="Письмо или бриф" placeholder="Вставьте сообщение клиента" minRows={3} />
        <label className="upload">
          Документы клиента
          <input type="file" multiple name="files" />
        </label>
        <small>PDF, DOCX, PPTX, XLSX, HTML, TXT или Markdown. Оригинал и извлечённый текст сохранятся в материалах.</small>
        <details><summary>Сайт и конкуренты — дополнительные сведения</summary>
        <Stack gap="sm">
        <TextInput
          type="url"
          name="site"
          label="Сайт клиента"
          placeholder="https://"
          defaultValue={p?.site}
        />
        <Group grow>
          <Textarea
            name="visual"
            label="Конкуренты по дизайну"
            placeholder="По одной ссылке на строку"
            defaultValue={p?.visual}
          />
          <Textarea
            name="logic"
            label="Конкуренты по логике"
            placeholder="По одной ссылке на строку"
            defaultValue={p?.logic}
          />
        </Group>
        </Stack></details>
        <Button type="submit">{p ? 'Сохранить материалы' : 'Создать проект'}</Button>
      </Stack>
    </form>
  );
}

export function Sources({ p, change, go }: Props) {
  const [kind, setKind] = useState('Встреча');
  const [title, setTitle] = useState('');
  const [occurredAt, setOccurredAt] = useState(() => new Date().toISOString().slice(0, 16));
  const [text, setText] = useState('');
  return (
    <div className="split">
      <article>
        <h2>Сайт, конкуренты и файлы</h2>
        <ProjectForm
          p={p}
          save={(project) => {
            change(project);
            go('Документы');
          }}
        />
      </article>
      <details className="material-extra">
        <summary>Добавить встречу, расшифровку или другую запись</summary>
        <article>
          <h2>Новая запись</h2>
          <Stack>
            <NativeSelect
              label="Вид материала"
              data={kinds}
              value={kind}
              onChange={(e) => setKind(e.target.value)}
            />
            <TextInput
              label="Название записи"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder={kind === 'Встреча' ? 'Например, планирование работ' : `Название: ${kind.toLowerCase()}`}
            />
            <TextInput
              type="datetime-local"
              label="Дата и время встречи или материала"
              value={occurredAt}
              onChange={(e) => setOccurredAt(e.target.value)}
            />
            <Textarea
              label="Содержание"
              minRows={8}
              autosize
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Итоги встречи, новый текст, расшифровка или фрагмент изменений…"
            />
            <Button
              disabled={!text.trim()}
              onClick={() => {
                change({
                  sources: [
                    ...p.sources,
                    {
                      kind,
                      title: title.trim() || `${kind} № ${p.sources.length + 1}`,
                      text,
                      occurredAt: occurredAt ? new Date(occurredAt).toISOString() : undefined,
                    },
                  ],
                });
                setTitle('');
                go('Документы');
              }}
            >
              Добавить в проект
            </Button>
            <Button variant="default" onClick={() => go('Изменения')}>
              Проверить влияние на руководство
            </Button>
          </Stack>
        </article>
      </details>
      <details className="material-extra">
        <summary>Загрузить сохранённые страницы сайта</summary>
        <SnapshotImport p={p} change={change} />
      </details>
    </div>
  );
}

export function Questions({ p, change }: Props) {
  const [filter, setFilter] = useState('Открытые');
  const [text, setText] = useState('');
  const visible = p.questions
    .map((q, i) => ({ ...q, i }))
    .filter((q) => filter === 'Все' || q.closed === (filter === 'Закрытые'));
  const agenda = visible.map((q) => `Q-${q.i + 1}. ${q.text}${q.answer ? '\n' + q.answer : ''}`).join('\n\n');
  return (
    <Stack>
      <Group>
        <NativeSelect
          aria-label="Статус вопросов"
          value={filter}
          data={['Открытые', 'Закрытые', 'Все']}
          onChange={(e) => setFilter(e.target.value)}
        />
        <Button variant="default" disabled={!visible.length} onClick={() => download('Повестка.md', agenda)}>
          Скачать повестку ({visible.length})
        </Button>
      </Group>
      <Group>
        <TextInput
          style={{ flex: 1 }}
          value={text}
          onChange={(e) => setText(e.target.value)}
          aria-label="Новый вопрос"
          placeholder="Что уточнить у клиента?"
        />
        <Button
          disabled={!text.trim()}
          title={!text.trim() ? 'Введите вопрос' : undefined}
          onClick={() => {
            change({ questions: [...p.questions, question(text)] });
            setText('');
            setFilter('Открытые');
          }}
        >
          Добавить вопрос
        </Button>
      </Group>
      {!visible.length && <article>В этом списке пока нет вопросов.</article>}
      {visible.map((q) => {
        const edit = (values: Partial<typeof q>) =>
          change({ questions: p.questions.map((item, i) => (q.i === i ? { ...item, ...values } : item)) });
        return (
          <article key={q.i}>
            <small>
              Q-{q.i + 1} · {q.origin} · {q.closed ? 'Закрыт' : 'Открыт'}
            </small>
            <h3>{q.text}</h3>
            {q.closed ? (
              <Group align="end">
                <p className="question-answer" style={{ flex: 1 }}>{q.answer || 'Ответ не записан.'}</p>
                <Button variant="default" onClick={() => edit({ closed: false })}>Уточнить ответ</Button>
              </Group>
            ) : (
              <Group align="end">
                <Textarea
                  style={{ flex: 1 }}
                  aria-label={`Ответ ${q.i + 1}`}
                  placeholder="Ответ и основание решения"
                  value={q.answer}
                  onChange={(e) => edit({ answer: e.target.value })}
                />
                <Button
                  disabled={!q.answer.trim()}
                  title={!q.answer.trim() ? 'Сначала введите ответ' : undefined}
                  onClick={() => edit({ closed: true })}
                >
                  Закрыть вопрос
                </Button>
              </Group>
            )}
          </article>
        );
      })}
    </Stack>
  );
}

export const links = [
  'Входные данные',
  'Документы',
  'Входные данные',
  'Требования',
  'Вопросы',
  'Вопросы',
  'Структура',
  'ТЗ',
  'Экспорт',
];
export function results(p: Project) {
  return [
    !!p.reports[0],
    !!p.reports[1],
    !!p.reports[2],
    !!p.req.length && p.req.every(r=>r.trim()) && new Set(p.req).size===p.req.length,
    !!p.reports[4],
    !!p.questions.length && !openCount(p),
    !!p.reports[6],
    !!p.spec.trim() && !p.stale,
    !!p.spec.trim() && !p.stale,
  ];
}
export const readiness = (p: Project) =>
  results(p).map((ok, i) => ok && (!gates[i] || p.approved.includes(i)));
export function Workday({ p, go }: Props) {
  const pending = p.chapters.filter((chapter) => chapter.pending).length;
  const latest = p.versions.at(-1);
  const allTasks = p.tasks ?? [];
  const taskVersion = allTasks.length ? Math.max(...allTasks.map((task) => task.version)) : 0;
  const tasks = allTasks.filter((task) => task.version === taskVersion);
  const taskPlan = p.versions[taskVersion - 1];
  const totals = taskPlan ? taskTotals(taskPlan.plannedHours ?? taskPlan.hours, tasks) : null;
  const openGates = gates.flatMap((gate, i) => (gate && results(p)[i] && !p.approved.includes(i) ? [{ gate, step: i + 1 }] : []));
  const attention = [
    openCount(p) > 0 && { label: `Ответить на вопросы · ${openCount(p)}`, page: 'Вопросы' },
    p.stale && { label: 'Обновить устаревшее ТЗ', page: 'ТЗ' },
    pending > 0 && { label: `Переснять экраны · ${pending}`, page: 'Снимки' },
    openGates.length > 0 && { label: `Согласовать этапы · ${openGates.length}`, page: 'Согласования' },
    latest && !latest.approvedAt && { label: `Отправить смету № ${p.versions.length} клиенту`, page: 'Смета' },
  ].filter(Boolean) as { label: string; page: string }[];
  return (
    <Stack>
      <h2>Сегодня</h2>
      {attention.length ? (
        <div className="today-list">
          {attention.map((item) => (
            <button key={item.page + item.label} onClick={() => go(item.page)}>
              {item.label} <span aria-hidden>→</span>
            </button>
          ))}
        </div>
      ) : (
        <p>Срочных задач нет. Проверьте материалы или доску этапов.</p>
      )}
      <article>
        <h2>Смета</h2>
        <Group justify="space-between">
          <span>{latest ? `Редакция № ${p.versions.length} · к оплате ${latest.hours} ч${latest.approvedAt ? ' · согласована клиентом' : ' · ждёт согласования'}` : 'Пока нет сохранённых редакций'}</span>
          <Button onClick={() => go('Смета')}>{latest ? 'Проверить смету' : 'Подготовить смету'}</Button>
        </Group>
      </article>
      <article>
        <h2>Исполнение</h2>
        {tasks.length ? (
          <>
            <p>
              Редакция № {taskVersion} · задач {tasks.length} · факт {totals?.actual ?? '—'} ч
              {taskPlan ? ` из ${taskPlan.plannedHours ?? taskPlan.hours} ч` : ''}
              {totals?.forecast != null ? ` · прогноз ${totals.forecast} ч` : ''}
            </p>
            <ul>
              {tasks.slice(-5).reverse().map((task) => (
                <li key={task.number}>
                  {task.number} · {task.scope} · {roles[task.role]} · факт {task.actual ?? '—'} ч
                  {task.remaining != null ? ` · остаток ${task.remaining} ч` : ''}
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p>Задачи появятся после согласования редакции сметы.</p>
        )}
      </article>
      <article>
        <h2>Последние материалы</h2>
        {p.sources.length ? (
          <ul>{p.sources.slice(-3).reverse().map((source, i) => <li key={i}>{source.kind} · {source.title}</li>)}</ul>
        ) : (
          <Button variant="default" onClick={() => go('Входные данные')}>Добавить материалы</Button>
        )}
      </article>
    </Stack>
  );
}

const toolGroups = {
  'Обзор': ['Доска', 'Рабочий день'],
  'Материалы': ['Документы', 'Входные данные'],
  'Вопросы и решения': ['Вопросы', 'Решения', 'Согласования'],
  'Смета': ['Смета'],
  'Документация': ['Требования', 'Экспертиза', 'Структура', 'ТЗ', 'Приёмка', 'Руководство', 'Изменения', 'Снимки', 'Экспорт'],
};

export function Tools({ go }: Props) {
  return (
    <Stack>
      {Object.entries(toolGroups).map(([title, tools]) => (
        <article key={title}>
          <h2>{title}</h2>
          <Group>
            {tools.map((tool) => (
              <Button key={tool} variant="default" onClick={() => go(tool)}>{screenLabel(tool)}</Button>
            ))}
          </Group>
        </article>
      ))}
    </Stack>
  );
}

export function Board({ p, go }: Props) {
  const ready = readiness(p);
  const next = ready.indexOf(false);
  const entries: [string, string, string][][] = [
    [
      ['Материалы проекта', `${p.sources.length} записей · ${p.snapshots?.length ?? 0} снимков`, 'Документы'],
      ['Сайт клиента', p.site || 'Добавить адрес', 'Входные данные'],
      [
        'Конкуренты',
        `${urls(p.visual).length} по дизайну · ${urls(p.logic).length} по логике`,
        'Входные данные',
      ],
    ],
    [
      ['Аудит сайта', p.reports[1] || 'Подготовить обзор', 'Документы'],
      ['Карта страниц', `${new Set(p.rows.map((r) => r.page)).size} разделов сметы`, 'Смета'],
    ],
    [
      ...urls(p.visual).map((s): [string, string, string] => [s, 'Дизайн', 'Входные данные']),
      ...urls(p.logic).map((s): [string, string, string] => [s, 'Логика', 'Входные данные']),
      ['Выводы анализа', p.reports[2] || 'Записать выводы', 'Документы'],
    ],
    [
      ['Реестр требований', `${p.req.length} требований`, 'Требования'],
      ['P4C · Экспертиза', p.review ? 'Есть заключение' : 'Проверить требования', 'Экспертиза'],
      ['Предварительная смета', `${p.rows.length} работ`, 'Смета'],
    ],
    [
      ['Расхождения', p.reports[4] || 'Добавить результаты', 'Документы'],
      ['Вопросы клиенту', `${openCount(p)} открыто`, 'Вопросы'],
    ],
    [
      ['Повестка встречи', 'Собрать из вопросов', 'Вопросы'],
      ...p.questions
        .filter((q) => !q.closed)
        .map((q): [string, string, string] => [q.text, q.origin, 'Вопросы']),
    ],
    [['Структура и содержание', p.reports[6] || 'Подготовить структуру', 'Структура']],
    [['Техническое задание', p.spec ? 'Есть черновик' : 'Собрать из требований', 'ТЗ']],
    [['Выдача клиенту', 'ТЗ, сметы, руководства', 'Экспорт']],
  ];
  return (
    <>
      <div className="toolbar">
        <b>Исследование и ТЗ</b>
        <span>{ready.filter(Boolean).length} из 9 этапов</span>
        <NativeSelect size="xs" aria-label="Перейти к этапу" value="" data={[{value:'',label:'К этапу…'},...phases.map((s,i)=>({value:String(i),label:`Этап ${i+1} · ${s}`}))]} onChange={e=>{
          if(e.target.value)document.getElementById(`phase-${e.target.value}`)?.scrollIntoView({inline:'start',block:'nearest'});
        }}/>
        <Button
          size="xs"
          variant="light"
          onClick={() => go(next < 0 ? 'Экспорт' : results(p)[next] ? 'Согласования' : links[next])}
        >
          {next < 0 ? 'К выдаче' : `Далее · ${results(p)[next] ? 'Согласование' : phases[next]}`} →
        </Button>
      </div>
      <div className="lanes" tabIndex={0} aria-label="Девять этапов исследования">
        {phases.map((title, i) => (
          <section key={title} id={`phase-${i}`}>
            <div className="laneHead">
              <code>P{i + 1}</code>
              <h2>{title}</h2>
              <i className={ready[i] ? 'done' : i === next ? 'active' : ''} />
            </div>
            {entries[i].map(([name, detail, screen], j) => (
              <button key={j} className="ticket" onClick={() => go(screen)}>
                <code>{screenLabel(screen)} ↗</code>
                <strong>{name}</strong>
                <small>{detail}</small>
              </button>
            ))}
            {gates[i] && (
              <button className="gate" onClick={() => go('Согласования')}>
                {p.approved.includes(i) ? '✓ Согласовано' : '○ Согласовать этап'}
              </button>
            )}
            <small className="bottom">
              {ready[i] ? 'Готово' : i === next ? 'Следующий шаг' : 'В работе'}
            </small>
          </section>
        ))}
      </div>
    </>
  );
}

export function Research({ p, change, go, screen }: Props & { screen: string }) {
  const [text, setText] = useState('');
  if (screen === 'Согласования')
    return (
      <Stack>
        {gates.map(
          (gate, i) =>
            gate && (
              <article key={gate}>
                <Checkbox
                  label={`Этап ${i + 1} · ${gate}`}
                  checked={p.approved.includes(i)}
                  disabled={!results(p)[i] && !p.approved.includes(i)}
                  onChange={(e) =>
                    change({
                      approved: e.target.checked ? [...p.approved, i] : p.approved.filter((v) => v !== i),
                    })
                  }
                />
                {!results(p)[i] && <p>Сначала подготовьте результат этапа.</p>}
                <Button variant="default" onClick={() => go('Доска')}>
                  Открыть этап P{i + 1}
                </Button>
              </article>
            ),
        )}
      </Stack>
    );
  if (screen === 'Требования')
    return (
      <Stack>
        <Group>
          <TextInput
            placeholder="Новое требование"
            aria-label="Новое требование"
            value={text}
            onChange={(e) => setText(e.target.value)}
            style={{ flex: 1 }}
          />
          <Button
            disabled={!text.trim()}
            onClick={() => {
              change({ req: [...p.req, text] });
              setText('');
            }}
          >
            Добавить
          </Button>
          <Button variant="default" onClick={() => go('Экспертиза')}>
            Проверка требований →
          </Button>
        </Group>
        {p.req.map((r, i) => (
          <TextInput
            key={i}
            label={`FR-${i + 1}`}
            value={r}
            onChange={(e) => change({ req: p.req.map((s, j) => (j === i ? e.target.value : s)) })}
          />
        ))}
      </Stack>
    );
  if (screen === 'Экспорт')
    return (
      <Stack>
        <article>
          <h2>Техническое задание</h2>
          <QuestionCheck p={p} go={go} />
          <DecisionSummary p={p} go={go} />
          <ScopeReview p={p} go={go} change={change} compact />
          <Group>
            <Button disabled={!p.spec} title={!p.spec ? 'Сначала соберите черновик ТЗ' : undefined}
              onClick={() => download('ТЗ.md', p.spec)}>
              Скачать черновик
            </Button>
            <Button
              disabled={!p.spec || !p.approved.includes(8)}
              title={!p.spec ? 'Сначала соберите черновик ТЗ' : !p.approved.includes(8) ? 'Согласуйте этап 9' : undefined}
              onClick={() => download('ТЗ-финал.md', p.spec)}
            >
              Скачать согласованное ТЗ
            </Button>
            <Button variant="default" onClick={() => go('Согласования')}>
              Согласования
            </Button>
          </Group>
        </article>
        {['Смета', 'Руководство'].map((s, i) => (
          <article key={s}>
            <h2>
              {s} · {i ? p.history.length : p.versions.length} ред.
            </h2>
            <Button onClick={() => go(s)}>Выбрать редакцию →</Button>
          </article>
        ))}
      </Stack>
    );
  if (screen === 'Документы')
    return (
      <Stack>
        <Group>
          <Button onClick={() => go('Входные данные')}>Добавить источник</Button>
          <Button variant="default" onClick={() => go('ТЗ')}>
            Собрать ТЗ
          </Button>
        </Group>
        <PageLibrary snapshots={p.snapshots} />
        {p.sources.map((s, i) => (
          <article key={i}>
            <small>
              {s.kind} · SRC-{i + 1}
            </small>
            <h3>{s.title}</h3>
            {s.fileId && <a href={`/api/projects/${encodeURIComponent(p.id)}/files/${encodeURIComponent(s.fileId)}`} download>Скачать оригинал · {s.fileName}</a>}
            {s.extraction && <div>
              <p>{s.extraction.method}{s.extraction.pages > 0 && ` · Страниц с текстом ${s.extraction.extracted} из ${s.extraction.pages}`}</p>
              {s.extraction.warnings.length > 0 && <details open={s.extraction.warnings.length < 4}>
                <summary>Нужна сверка ({s.extraction.warnings.length})</summary>
                <ul>{s.extraction.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>
              </details>}
              {s.sha256 && p.sources.slice(0, i).some(item => item.sha256 === s.sha256) && <p>Такой файл уже есть в материалах проекта.</p>}
            </div>}
            {s.text.length > 1200 ? <details><summary>Показать текст · {s.text.length.toLocaleString('ru-RU')} знаков</summary><div className="pre">{s.text}</div></details> : <div className="pre">{s.text}</div>}
            {s.file && (
              <Button
                variant="light"
                onClick={() => {
                  const a = document.createElement('a');
                  a.href = URL.createObjectURL(s.file!);
                  a.download = s.title;
                  a.click();
                  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
                }}
              >
                Скачать оригинал
              </Button>
            )}
          </article>
        ))}
        {[0, 1, 2, 4].map((i) => (
          <Textarea
            key={i}
            label={`Этап ${i + 1} · ${phases[i]}`}
            placeholder="Запишите результат проверки"
            value={p.reports[i] || ''}
            onChange={(e) => change({ reports: { ...p.reports, [i]: e.target.value } })}
          />
        ))}
      </Stack>
    );
  const spec = screen === 'ТЗ',
    review = screen === 'Экспертиза';
  const current = spec ? p.spec : review ? p.review : p.reports[6] || '';
  const write = (value: string) =>
    change(
      spec
        ? {
            spec: value,
            stale: false,
            approved: p.approved.filter((v) => v !== 8),
          }
        : review
          ? { review: value }
          : { reports: { ...p.reports, 6: value } },
    );
  const pages = [...new Set(p.rows.filter((r) => r.included).map((r) => r.page))];
  const draft = spec
    ? `# ${p.name}\n\n## Структура\n${p.reports[6] || pages.join('\n')}\n\n## Требования\n${p.req.map((r, i) => `FR-${i + 1} ${r}`).join('\n')}\n\n## Решения и вопросы\n${p.questions.map(questionLine).join('\n')}`
    : review
      ? `Локальная проверка · ${p.req.length} требований\nПустые строки: ${p.req.filter((r) => !r.trim()).length}\nПовторы: ${p.req.length - new Set(p.req).size}\nНужно уточнить: ${openCount(p)}\n\nЗаключение эксперта:\n`
      : pages
          .map(
            (page) =>
              `${page} — ${p.rows
                .filter((r) => r.included && r.page === page)
                .map((r) => r.feature)
                .join(', ')}`,
          )
          .join('\n');
  return (
    <Stack>
      <p>
        {review
          ? 'P4C · Проверка списка и ручное заключение без вызова модели.'
          : spec
            ? 'Здесь собираются требования, структура, решения и открытые вопросы.'
            : 'Уточните назначение страниц, состав блоков и содержание.'}
      </p>
      <Group>
        <Button
          disabled={!draft}
          onClick={() => {
            if (!current || confirm('Заменить текущий текст?')) write(draft);
          }}
        >
          {spec ? 'Собрать черновик ТЗ' : review ? 'Проверить список' : 'Взять страницы сметы'}
        </Button>
        <Button variant="default" onClick={() => go(spec ? 'Экспорт' : 'ТЗ')}>
          {spec ? 'Экспорт' : 'Перейти к ТЗ'} →
        </Button>
      </Group>
      {spec && <PageLibrary snapshots={p.snapshots} insert={citation => write(`${current}\n\n## Источник страницы\n${citation}`)} />}
      {spec && p.stale && <p role="alert">Изменились вводные. Пересоберите черновик или уточните текст перед согласованием.</p>}
      {spec && <ScopeReview p={p} change={change} go={go} />}
      {spec && <DecisionSummary p={p} go={go} />}
      {spec && <QuestionCheck p={p} go={go} add={(value) => change({ spec: value, approved: p.approved.filter(v => v !== 8) })} />}
      <Textarea
        label={screen}
        autosize
        minRows={15}
        value={current}
        onChange={(e) => write(e.target.value)}
      />
    </Stack>
  );
}

function QuestionCheck({ p, go, add }: Pick<Props, 'p' | 'go'> & { add?: (value: string) => void }) {
  if (!p.spec.trim()) return null;
  const { total, missing, insert } = checkQuestions(p);
  if (!total) return null;
  return <Stack gap="xs">
    <b role="status">Открытые вопросы в ТЗ · {total - missing.length} из {total}</b>
    {!!missing.length && <>
      <small>В разделе вопросов не найдены следующие записи. Проверьте номера и формулировки.</small>
      {missing.map(i => <Group key={i} gap="xs">
        <span style={{ flex: '1 1 240px', overflowWrap: 'anywhere' }}>Q-{i + 1} · {p.questions[i].text}</span>
        {add && <Button variant="light" onClick={() => add(insert(i))}>Вставить Q-{i + 1}</Button>}
      </Group>)}
      {!add && <Group><Button variant="light" onClick={() => go('ТЗ')}>Проверить в ТЗ</Button></Group>}
    </>}
  </Stack>;
}
