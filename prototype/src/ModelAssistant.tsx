import { useEffect, useRef, useState } from 'react';
import { Button, Stack, Textarea } from '@mantine/core';
import { getModelStatus, listModelAttempts, runModel } from './api';
import type { ModelAttempt } from './api';

export function ModelAssistant({ projectId, chapterName, onApply }: {
  projectId: string;
  chapterName?: string;
  onApply: (text: string) => void;
}) {
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [checking, setChecking] = useState(true);
  const [request, setRequest] = useState('');
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [statusVersion, setStatusVersion] = useState(0);
  const [attempts, setAttempts] = useState<ModelAttempt[]>([]);
  const [attemptsLoading, setAttemptsLoading] = useState(false);
  const [attemptsError, setAttemptsError] = useState('');
  const [attemptsVersion, setAttemptsVersion] = useState(0);
  const active = useRef(true);
  const running = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);
  useEffect(() => {
    let ignore = false;
    setChecking(true);
    setError('');
    getModelStatus().then((status) => {
      if (!ignore) setConfigured(status.configured);
    }).catch((cause: unknown) => {
      if (!ignore) {
        setConfigured(null);
        setError(cause instanceof Error ? cause.message : 'Не удалось проверить исполнителя');
      }
    }).finally(() => { if (!ignore) setChecking(false); });
    return () => { ignore = true; };
  }, [statusVersion]);
  useEffect(() => {
    let ignore = false;
    setAttemptsError('');
    if (!projectId) {
      setAttempts([]);
      setAttemptsLoading(false);
      return;
    }
    setAttemptsLoading(true);
    listModelAttempts(projectId).then((items) => {
      if (!ignore) setAttempts([...items].sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at)).slice(0, 10));
    }).catch((cause: unknown) => {
      if (!ignore) setAttemptsError(cause instanceof Error ? cause.message : 'Не удалось загрузить попытки');
    }).finally(() => { if (!ignore) setAttemptsLoading(false); });
    return () => { ignore = true; };
  }, [projectId, attemptsVersion]);

  const generate = async () => {
    if (running.current || !configured || !request.trim() || !projectId) return;
    running.current = true;
    setBusy(true);
    setError('');
    setMessage('');
    setDraft('');
    try {
      const result = await runModel(projectId, request.trim());
      if (active.current) {
        if (!result.text?.trim()) throw new Error('Исполнитель вернул пустой черновик');
        setDraft(result.text);
      }
    } catch (cause) {
      if (active.current) setError(cause instanceof Error ? cause.message : 'Исполнитель недоступен');
    } finally {
      running.current = false;
      if (active.current) {
        setBusy(false);
        setAttemptsVersion((value) => value + 1);
      }
    }
  };

  return <article>
    <Stack>
      <h2>Помощник по тексту</h2>
      <small>Исполнитель и бюджет задаются сервером. Запрос отправляется только по кнопке. Результат — черновик для ручной проверки.</small>
      <div role="status">{checking ? 'Проверка исполнителя…' : configured === true ? 'Исполнитель подключён' : configured === false ? 'Исполнитель не настроен. Обратитесь к администратору сервера.' : 'Статус исполнителя недоступен'}</div>
      <Button variant="default" disabled={checking || busy} onClick={() => setStatusVersion((value) => value + 1)}>Проверить доступность</Button>
      <Textarea label="Задание для помощника" minRows={3} value={request} onChange={(event) => setRequest(event.target.value)} />
      <Button disabled={!configured || checking || busy || !projectId || !request.trim()} onClick={generate}>{busy ? 'Готовим черновик…' : 'Запросить черновик'}</Button>
      {!projectId && <small>Помощник доступен только в сохранённом проекте: учебный проект на сервере не сохраняется.</small>}
      {error && <div role="alert">{error}</div>}
      {draft && <>
        <Textarea label="Черновик модели — проверьте перед применением" minRows={5} autosize value={draft} onChange={(event) => setDraft(event.target.value)} />
        <Button variant="default" disabled={!chapterName || !draft.trim() || busy} onClick={() => {
          onApply(draft);
          setDraft('');
          setMessage(`Черновик применён к главе «${chapterName}». Изменения сохраняются автоматически.`);
        }}>Заменить текст главы «{chapterName || 'выберите главу'}»</Button>
      </>}
      <div role="status">{message}</div>
      <details>
        <summary>Последние попытки модели · до 10 записей</summary>
        <Stack gap="sm" mt="sm">
          <Button variant="default" disabled={!projectId || attemptsLoading || busy} onClick={() => setAttemptsVersion((value) => value + 1)}>Обновить попытки</Button>
          <div role="status">{attemptsLoading ? 'Загрузка попыток…' : ''}</div>
          {attemptsError && <div role="alert">{attemptsError}</div>}
          {!attemptsLoading && !attemptsError && !attempts.length && <p>Попыток пока нет.</p>}
          {attempts.map((attempt) => <details key={attempt.id}>
            <summary>{new Date(attempt.started_at).toLocaleString('ru-RU')} · {attempt.model} · {attempt.status}</summary>
            <dl style={{ overflowWrap: 'anywhere' }}>
              <dt>Исполнитель и модель</dt><dd>{attempt.provider} · {attempt.model}</dd>
              <dt>Задание / версия промпта</dt><dd>{attempt.task_id} / {attempt.prompt_version}</dd>
              <dt>Идентификатор попытки</dt><dd>{attempt.id}</dd>
              <dt>Начало</dt><dd>{new Date(attempt.started_at).toLocaleString('ru-RU')}</dd>
              <dt>Завершение</dt><dd>{attempt.finished_at ? new Date(attempt.finished_at).toLocaleString('ru-RU') : 'Не зафиксировано'}</dd>
              <dt>Длительность</dt><dd>{attempt.duration_ms == null ? 'Неизвестна' : `${attempt.duration_ms} мс`}</dd>
              <dt>Входные / выходные токены</dt><dd>{attempt.input_tokens ?? 'Неизвестно'} / {attempt.output_tokens ?? 'Неизвестно'}</dd>
              <dt>Стоимость</dt><dd>{attempt.cost_amount == null
                ? 'Неизвестна — исполнитель не сообщил стоимость'
                : `${attempt.cost_amount} ${attempt.currency || '(валюта неизвестна)'}${attempt.cost_complete ? '' : ' · неполные данные, итоговая стоимость неизвестна'}`}</dd>
              <dt>Полнота учёта стоимости</dt><dd>{attempt.cost_complete ? 'Полная' : 'Неполная'}</dd>
              {attempt.error_code && <><dt>Код ошибки</dt><dd>{attempt.error_code}</dd></>}
            </dl>
          </details>)}
        </Stack>
      </details>
    </Stack>
  </article>;
}
