import { useEffect, useRef, useState } from 'react';
import { Button, Checkbox, Group, NativeSelect, Stack, Textarea, TextInput } from '@mantine/core';
import { Props, Chapter, chapter, download } from './project';
import { CodeEvidencePanel } from './CodeEvidence';
import { ModelAssistant } from './ModelAssistant';
import { ApiError, createGuideRelease, downloadGuideRelease, listGuideReleases, waitForGuideSave } from './api';
import type { GuideRelease } from './api';
import type { Project } from './project';

function GuideReleases({ p }: { p: Project }) {
  const [releases, setReleases] = useState<GuideRelease[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [refresh, setRefresh] = useState(0);
  const current = useRef(p);
  current.current = p;
  const controller = useRef<AbortController | null>(null);
  const active = useRef(true);
  const running = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; controller.current?.abort(); };
  }, []);
  useEffect(() => {
    let ignore = false;
    setLoading(true);
    setError('');
    if (!p.id) {
      setLoading(false);
      return;
    }
    listGuideReleases(p.id).then((items) => {
      if (!ignore) setReleases(items);
    }).catch((cause: unknown) => {
      if (!ignore) setError(cause instanceof Error ? cause.message : 'Не удалось загрузить выпуски');
    }).finally(() => { if (!ignore) setLoading(false); });
    return () => { ignore = true; };
  }, [p.id, refresh]);

  const release = async () => {
    if (running.current || !p.id) return;
    running.current = true;
    setBusy(true);
    setError('');
    setMessage('Ожидание автосохранения…');
    const snapshot = p;
    const request = new AbortController();
    controller.current = request;
    try {
      const revision = await waitForGuideSave(snapshot, request.signal);
      if (current.current.chapters !== snapshot.chapters || current.current.name !== snapshot.name) {
        throw new Error('Во время ожидания руководство изменилось. Дождитесь автосохранения и повторите выпуск.');
      }
      if (!active.current) return;
      setMessage('Сборка DOCX и PDF…');
      const record = await createGuideRelease(snapshot.id, revision);
      if (active.current) {
        setReleases((items) => [record, ...items.filter((item) => item.id !== record.id)]);
        setMessage(`Выпуск ревизии ${record.revision} сохранён на сервере.`);
      }
    } catch (cause) {
      if (active.current) {
        setMessage('');
        setError(cause instanceof ApiError && cause.status === 409
          ? 'Проект изменился на сервере. Дождитесь автосохранения и повторите выпуск позже. Если конфликт сохраняется, откройте проект заново.'
          : cause instanceof Error ? cause.message : 'Не удалось выпустить руководство');
      }
    } finally {
      running.current = false;
      if (active.current) setBusy(false);
    }
  };
  const downloadRelease = async (record: GuideRelease, format: 'docx' | 'pdf') => {
    setDownloading(true);
    setError('');
    try {
      await downloadGuideRelease(p.id, record.id, format);
    } catch (cause) {
      if (active.current) setError(cause instanceof Error ? cause.message : 'Не удалось скачать выпуск');
    } finally {
      if (active.current) setDownloading(false);
    }
  };

  return <article>
    <Stack>
      <h2>Выпуск руководства</h2>
      <small>DOCX и PDF содержат только текст. Учебные отметки снимков не являются изображениями и в выпуск не включаются. История выпусков хранится отдельно на сервере.</small>
      <Group>
        <Button disabled={!p.id || !p.chapters.length || busy || loading} onClick={release}>{busy ? 'Выпускаем…' : 'Выпустить DOCX и PDF'}</Button>
        <Button variant="default" disabled={!p.id || loading || busy} onClick={() => setRefresh((value) => value + 1)}>Обновить историю выпусков</Button>
      </Group>
      {!p.id && <small>Учебный проект нельзя выпустить: создайте свой проект и добавьте материалы.</small>}
      <div role="status">{loading ? 'Загрузка истории выпусков…' : message}</div>
      {error && <div role="alert">{error}</div>}
      {!loading && p.id && !releases.length && <p>Сохранённых выпусков пока нет.</p>}
      {releases.map((record) => <div key={record.id}>
        <p>Ревизия {record.revision} · {new Date(record.created_at).toLocaleString('ru-RU')} · глав: {record.chapters}</p>
        <Group>{(['docx', 'pdf'] as const).map((format) => <Button key={format} variant="default" disabled={downloading} onClick={() => downloadRelease(record, format)}>
          Скачать {format.toUpperCase()} · {record.files[format].size} байт
        </Button>)}</Group>
        <details><summary>Контрольные суммы файлов</summary>
          {(['docx', 'pdf'] as const).map((format) => <p key={format} style={{ overflowWrap: 'anywhere' }}>{format.toUpperCase()} SHA-256: {record.files[format].sha256}</p>)}
        </details>
        {record.notes.map((note, i) => <p key={i}>{note}</p>)}
      </div>)}
    </Stack>
  </article>;
}

function manuscript(chapters: Chapter[]) {
  return chapters
    .map(
      (c, i) =>
        `## ${i + 1}. ${c.name} · ${c.role}\n\n${c.text}\n\n${c.screen ? 'Рисунок — ' + c.screen + ' · ' + (c.shot || 'нет снимка') : ''}`,
    )
    .join('\n\n');
}
export function Guide({ p, change, go, screen }: Props & { screen: string }) {
  const [index, select] = useState(0);
  const [source, setSource] = useState('');
  const [text, setText] = useState('');
  const [matches, setMatches] = useState<number[] | null>(null);
  const [wrong, setWrong] = useState(false);
  const [message, setMessage] = useState('');
  const [kind, setKind] = useState('Расшифровка встречи');
  const [step, setStep] = useState(0);
  const [setupOpen, setSetupOpen] = useState(!(p.repo || p.stand || p.build));
  const pending = p.chapters.filter((c) => c.pending);
  const edit = (i: number, values: Partial<Chapter>) =>
    change({ chapters: p.chapters.map((c, j) => (i === j ? { ...c, ...values } : c)) });
  const selected = p.chapters[index];
  const add = () => {
    select(p.chapters.length);
    change({ chapters: [...p.chapters, chapter('Новая глава')] });
  };
  const field = (key: 'repo' | 'base' | 'head' | 'stand' | 'build', label: string) => (
    <TextInput label={label} value={p[key]} onChange={(e) => change({ [key]: e.target.value })} />
  );
  const material = source ? p.sources[Number(source)] : undefined;
  const body = [material?.text, text].filter(Boolean).join('\n');
  const setup = (
    <details className="guide-setup" open={setupOpen}
      onToggle={(e) => setSetupOpen((e.currentTarget as HTMLDetailsElement).open)}>
      <summary>
        Основа руководства · {p.mode}
        {p.build ? ` · стенд ${p.build}` : ' · версия стенда не указана'}
        {p.stand ? ` · ${p.stand}` : ''}
      </summary>
      <Stack gap="sm" style={{ marginTop: 12 }}>
        <NativeSelect
          label="Источник"
          data={['Код', 'Админка']}
          value={p.mode}
          onChange={(e) => change({ mode: e.target.value })}
        />
        {p.mode === 'Код' && (
          <>
            {field('repo', 'GitLab для чтения или путь к выгрузке')}
            <Group grow>
              {field('base', 'Было')}
              {field('head', 'Стало')}
            </Group>
          </>
        )}
        {field('stand', 'Адрес административной панели')}
        {field('build', 'Подтверждённая версия стенда')}
        <small>
          В макете адреса служат для привязки материалов. Для проверки вставьте изменения кода или описание
          действий в админке.
        </small>
      </Stack>
    </details>
  );
  if (screen === 'Изменения')
    return (
      <Stack>
        <Group className="step-nav" aria-label="Шаги изменения">
          {['Основа', 'Изменение', 'Главы и сохранение'].map((label, i) => (
            <button key={label} aria-current={step === i ? 'step' : undefined} onClick={() => setStep(i)}>
              {i + 1}. {label}
            </button>
          ))}
        </Group>
        {step === 0 && <Stack>{setup}</Stack>}
        {step === 1 && <Stack>
          <article>
            <Stack>
              <h2>Что изменилось</h2>
              <NativeSelect
                label="Материал проекта"
                value={source}
                data={[
                  { value: '', label: 'Новая запись' },
                  ...p.sources.map((s, i) => ({ value: String(i), label: s.title })),
                ]}
                onChange={(e) => {
                  setSource(e.target.value);
                  setMatches(null);
                }}
              />
              {material && <div className="pre">{material.text}</div>}
              <NativeSelect
                label="Тип изменения"
                data={['Расшифровка встречи', 'Изменение контента', 'Изменения кода', 'Проверка админки']}
                value={kind}
                onChange={(e) => setKind(e.target.value)}
              />
              <Textarea
                label="Текст или фрагмент изменений"
                minRows={5}
                value={text}
                onChange={(e) => {
                  setText(e.target.value);
                  setMatches(null);
                }}
                placeholder="В карточке товара появилось поле «Артикул»"
              />
              {p.mode === 'Код' && <CodeEvidencePanel key={JSON.stringify([p.id,p.repo,p.base,p.head])} p={p} change={change} />}
              <Button
                disabled={!body.trim()}
                onClick={() => {
                  const words = body.toLowerCase().match(/[а-яёa-z]{5,}/g) ?? [];
                  const ids = p.chapters.flatMap((c, i) =>
                    words.some((w) => `${c.name} ${c.text} ${c.screen}`.toLowerCase().includes(w.slice(0, 5)))
                      ? [i]
                      : [],
                  );
                  setMatches(ids);
                  change({
                    chapters: p.chapters.map((c, i) => (ids.includes(i) ? { ...c, pending: true } : c)),
                  });
                }}
              >
                Проверить изменения
              </Button>
            </Stack>
          </article>
        </Stack>}
        {step === 2 && <Stack>
          <article>
            <h2>Затронутые главы</h2>
            <p>
              {matches === null
                ? 'Проверьте текст или отметьте главы вручную.'
                : `Совпадений по началу слов — ${matches.length}. Уточните выбор перед пересъёмкой.`}
            </p>
            {p.chapters.map((c, i) => (
              <Checkbox
                my="md"
                key={i}
                label={`${c.name} · ${c.role}`}
                checked={c.pending}
                onChange={(e) => edit(i, { pending: e.target.checked })}
              />
            ))}
            <Stack>
              <Button
                disabled={!body.trim()}
                onClick={() => {
                  const description = `${kind} · ${p.mode === 'Код' ? `${p.repo} ${p.base} → ${p.head}` : p.stand}\n${body}\nГлавы — ${pending.map((c) => c.name).join(', ') || 'нужна проверка'}`;
                  change({
                    changes: [...p.changes, description],
                    sources: text
                      ? [...p.sources, { kind, title: `${kind} № ${p.sources.length + 1}`, text }]
                      : p.sources,
                  });
                  go('Руководство');
                }}
              >
                Сохранить и уточнить главы
              </Button>
              <Button variant="default" onClick={() => go('Снимки')}>
                К пересъёмке ({pending.length}) →
              </Button>
            </Stack>
          </article>
          {p.changes.map((s, i) => (
            <article className="pre" key={i}>
              {s}
            </article>
          ))}
        </Stack>}
        <Group>
          {step > 0 && <Button variant="default" onClick={() => setStep(step - 1)}>Назад</Button>}
          {step < 2 && <Button onClick={() => setStep(step + 1)}>Далее</Button>}
        </Group>
      </Stack>
    );
  if (screen === 'Снимки')
    return (
      <Stack>
        <div className="split">
          {setup}
          <article>
            <Stack>
              <h2>Выборочная пересъёмка</h2>
              <small>
                Учебный запуск Playwright. Проверка роли и экрана имитируется. Реальных изображений и запросов
                на стенд нет.
              </small>
              <Checkbox
                label="Имитировать список вместо формы"
                checked={wrong}
                onChange={(e) => setWrong(e.target.checked)}
              />
              <Button
                disabled={!pending.length}
                onClick={() => {
                  const error =
                    !p.stand.trim() || !p.build.trim()
                      ? 'Укажите стенд и подтвердите его версию'
                      : wrong
                        ? 'Открыт список вместо формы'
                        : pending.some((c) => !c.screen.trim() || !c.role.trim())
                          ? 'Укажите роль и экран для выбранных глав'
                          : '';
                  const result = error
                    ? `${error}. Прежние снимки сохранены.`
                    : `Учебный запуск · ${p.build} · обновлено ${pending.length} из ${p.chapters.length}.`;
                  setMessage(result);
                  change({
                    log: [...p.log, `${result} ${pending.map((c) => c.name).join(', ')}`],
                    chapters: error
                      ? p.chapters
                      : p.chapters.map((c) => (c.pending ? { ...c, shot: p.build, pending: false } : c)),
                  });
                }}
              >
                Пересобрать снимки ({pending.length})
              </Button>
              <div role="status">{message}</div>
              <Button variant="default" onClick={() => go('Руководство')}>
                Вернуться к главам
              </Button>
            </Stack>
          </article>
        </div>
        {p.chapters.map((c, i) => (
          <article key={i}>
            <Checkbox
              checked={c.pending}
              label={`${c.name} · ${c.role} · ${c.screen || 'Укажите экран'} · ${c.shot || 'Нет снимка'}`}
              onChange={(e) => edit(i, { pending: e.target.checked })}
            />
          </article>
        ))}
        {p.log.map((s, i) => (
          <small key={i}>{s}</small>
        ))}
      </Stack>
    );
  return (
    <Stack>
      <div className="toolbar">
        <b>
          {p.name} · {p.chapters.length} глав
        </b>
        <Button variant="default" onClick={() => go('Изменения')}>
          Проверить изменения
        </Button>
        <Button variant="light" onClick={() => go('Снимки')}>
          Снимки ({pending.length})
        </Button>
      </div>
      <div className="split">
        <Stack className="guide-toc">
          <article>
            <h2>Оглавление проекта</h2>
            {p.chapters.map((c, i) => (
              <button className="menu" key={i} aria-pressed={index === i} onClick={() => select(i)}>
                {i + 1}. {c.name}
                {c.pending ? ' • проверить' : ''}
              </button>
            ))}
            <Button mt="sm" variant="default" onClick={add}>
              + Добавить главу
            </Button>
          </article>
          {setup}
        </Stack>
        <Stack>
          {selected && (
            <article>
              <Stack>
                <TextInput
                  label="Название главы"
                  value={selected.name}
                  onChange={(e) => edit(index, { name: e.target.value })}
                />
                <Group grow>
                  <TextInput
                    label="Роль"
                    value={selected.role}
                    onChange={(e) => edit(index, { role: e.target.value })}
                  />
                  <TextInput
                    label="Ожидаемый экран"
                    value={selected.screen}
                    onChange={(e) => edit(index, { screen: e.target.value })}
                  />
                </Group>
                <Textarea
                  label="Содержание главы"
                  minRows={7}
                  autosize
                  value={selected.text}
                  onChange={(e) => edit(index, { text: e.target.value })}
                />
                <Checkbox
                  label="Отметить для пересъёмки"
                  checked={selected.pending}
                  onChange={(e) => edit(index, { pending: e.target.checked })}
                />
              </Stack>
            </article>
          )}
          <ModelAssistant key={p.id || p.name} projectId={p.id} chapterName={selected?.name}
            onApply={(draft) => { if (selected) edit(index, { text: draft }); }} />
          <GuideReleases key={`releases-${p.id || p.name}`} p={p} />
          {p.changes.length > 0 && (
            <article className="pre">
              <h2>Последнее изменение</h2>
              {p.changes.at(-1)}
            </article>
          )}
          <article>
            <h2>Руководство целиком</h2>
            <details>
              <summary>Предпросмотр всех глав</summary>
              <div className="pre">{manuscript(p.chapters)}</div>
            </details>
            <Button
              disabled={!p.chapters.length}
              onClick={() =>
                change({
                  history: [...p.history, { version: `${p.history.length + 1}.0`, chapters: p.chapters }],
                })
              }
            >
              Собрать черновик
            </Button>
            {p.history.map((v, i) => (
              <div key={i}>
                <Button
                  variant="subtle"
                  onClick={() =>
                    download(`Руководство-${v.version}.md`, `# ${p.name}\n\n${manuscript(v.chapters)}`)
                  }
                >
                  ↓ Редакция {v.version} · {v.chapters.length} глав · Markdown
                </Button>
              </div>
            ))}
          </article>
        </Stack>
      </div>
    </Stack>
  );
}
