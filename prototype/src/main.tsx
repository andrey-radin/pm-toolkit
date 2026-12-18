import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Button, MantineProvider, Modal } from '@mantine/core';
import {
  Files,
  MessageCircleQuestion,
  Calculator,
  BookOpen,
  Menu,
  Plus,
  Layers,
} from 'lucide-react';
import { openCount, PersistedProject, plural, Project, sample, screenLabel, Source } from './project';
import { addSource, createProject, listProjects, saveProject } from './api';
import { FOCUSABLE, nextFocusIndex } from './menu';
import { Board, ProjectForm, Questions, Research, Sources, Tools, Workday } from './Discovery';
import { Decisions } from './Decisions';
import { Estimate } from './Estimate';
import { Guide } from './Guide';
import { Acceptance } from './AcceptancePanel';
import { Overview } from './Overview';
import { Search } from './Search';
import './style.css';

const sections = [
  { title: 'Обзор', home: 'Обзор', icon: Layers, pages: ['Обзор', 'Доска', 'Рабочий день', 'Инструменты'] },
  { title: 'Материалы', home: 'Документы', icon: Files, pages: ['Документы', 'Входные данные'] },
  { title: 'Вопросы и решения', home: 'Вопросы', icon: MessageCircleQuestion, pages: ['Вопросы', 'Решения', 'Согласования'] },
  { title: 'Смета', home: 'Смета', icon: Calculator, pages: ['Смета'] },
  { title: 'Документация', home: 'Требования', icon: BookOpen, pages: ['Требования', 'Экспертиза', 'Структура', 'ТЗ', 'Приёмка', 'Руководство', 'Изменения', 'Снимки', 'Экспорт'] },
];
const projectLine = (p: Project) =>
  `${plural(openCount(p), 'вопрос', 'вопроса', 'вопросов')} · ${plural(p.sources.length, 'материал', 'материала', 'материалов')}`;
function App() {
  const [projects, setProjects] = useState(sample);
  const [id, setId] = useState(0);
  const [screen, setScreen] = useState('Обзор');
  const [creating, create] = useState(false);
  const [menu, setMenu] = useState(false);
  const [storageReady, setStorageReady] = useState(false);
  const [saveStatus, setSaveStatus] = useState('Проверка локального хранилища…');
  const menuButton = useRef<HTMLButtonElement>(null);
  const navigation = useRef<HTMLElement>(null);
  const projectState = useRef<Project[]>(projects);
  const dirtyProjects = useRef(new Set<string>());
  const projectTouches = useRef(new Map<string, number>());
  const revisions = useRef(new Map<string, number>());
  const sourceCounts = useRef(new Map<string, number>());
  const saveTimers = useRef(new Map<string, number>());
  const saveQueue = useRef<Promise<void>>(Promise.resolve());
  projectState.current = projects;

  useEffect(() => {
    let active = true;
    listProjects()
      .then((saved) => {
        if (!active) return;
        for (const project of saved) {
          revisions.current.set(project.id, project.revision);
          sourceCounts.current.set(project.id, project.sources.length);
        }
        if (saved.length) setProjects(saved);
        setStorageReady(true);
        setSaveStatus(saved.length ? 'Локальные проекты загружены' : 'Хранилище подключено · учебные проекты не сохраняются');
      })
      .catch(() => {
        if (!active) return;
        setSaveStatus('Демонстрационный режим · изменения исчезнут после перезагрузки');
      });
    return () => {
      active = false;
      for (const timer of saveTimers.current.values()) window.clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    if (!storageReady) return;
    for (const project of projects) {
      if (!project.id || !dirtyProjects.current.has(project.id)) continue;
      const existing = saveTimers.current.get(project.id);
      if (existing) window.clearTimeout(existing);
      const timer = window.setTimeout(() => {
        const operation = saveQueue.current.then(async () => {
          let canonicalSources: Source[] | undefined;
          let latest: Project | undefined;
          while (true) {
            latest = projectState.current.find((item) => item.id === project.id);
            if (!latest) return;
            const sourceCount = sourceCounts.current.get(project.id) ?? 0;
            if (sourceCount >= latest.sources.length) break;
            const result = await addSource(
              project.id,
              revisions.current.get(project.id) ?? latest.revision,
              latest.sources[sourceCount],
            );
            revisions.current.set(project.id, result.revision);
            sourceCounts.current.set(project.id, result.sources.length);
            canonicalSources = result.sources;
          }

          latest = projectState.current.find((item) => item.id === project.id);
          if (!latest) return;
          if ((sourceCounts.current.get(project.id) ?? 0) < latest.sources.length) return;
          const touch = projectTouches.current.get(project.id) ?? 0;
          const payload = canonicalSources ? { ...latest, sources: canonicalSources } : latest;
          const saved = await saveProject(payload, revisions.current.get(project.id) ?? latest.revision);
          revisions.current.set(project.id, saved.revision);
          sourceCounts.current.set(project.id, saved.sources.length);
          setProjects((current) =>
            current.map((item) =>
              item.id === project.id
                ? {
                    ...item,
                    revision: saved.revision,
                    updatedAt: saved.updatedAt,
                    ...(item.sources.length === saved.sources.length ? { sources: saved.sources } : {}),
                  }
                : item,
            ),
          );
          if ((projectTouches.current.get(project.id) ?? 0) === touch) {
            dirtyProjects.current.delete(project.id);
            setSaveStatus('Все изменения сохранены');
          }
        });
        saveQueue.current = operation.catch((error: unknown) => {
          dirtyProjects.current.delete(project.id);
          setSaveStatus(error instanceof Error ? `Не сохранено: ${error.message}` : 'Не удалось сохранить проект');
        });
      }, 450);
      saveTimers.current.set(project.id, timer);
    }
  }, [projects, storageReady]);

  useEffect(() => {
    if (!menu) return;
    const panel = navigation.current;
    if (!panel) return;
    const items = () =>
      Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
        (element) => element.offsetParent !== null,
      );
    items()[0]?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        setMenu(false);
        menuButton.current?.focus();
        return;
      }
      if (event.key !== 'Tab') return;
      const focusable = items();
      if (!focusable.length) return;
      event.preventDefault();
      const current = focusable.indexOf(document.activeElement as HTMLElement);
      focusable[nextFocusIndex(focusable.length, current, event.shiftKey)].focus();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [menu]);

  const p = projects[id];
  const change = (values: Partial<Project>) => {
    if (p.id && storageReady) {
      dirtyProjects.current.add(p.id);
      projectTouches.current.set(p.id, (projectTouches.current.get(p.id) ?? 0) + 1);
      setSaveStatus('Сохраняем изменения…');
    }
    setProjects((list) => list.map((item, i) => {
      if(i!==id)return item;
      const updated={...item,...values};
      const staleGates=new Set<number>();
      for(const step of [0,2,4,6]){
        if(updated.reports[step]!==item.reports[step]) staleGates.add(step);
      }
      if(updated.sources.length!==item.sources.length || updated.site!==item.site || updated.snapshots!==item.snapshots) staleGates.add(0);
      if(updated.snapshots!==item.snapshots && updated.snapshots?.at(-1)?.kind==='Конкурент') staleGates.add(2);
      if(updated.visual!==item.visual || updated.logic!==item.logic) staleGates.add(2);
      if(updated.req!==item.req || updated.questions!==item.questions || updated.name!==item.name ||
        updated.reports[6]!==item.reports[6] || (!item.reports[6] && updated.rows!==item.rows)) {
        updated.stale=!!item.spec;
        staleGates.add(8);
      }
      updated.approved=updated.approved.filter(step=>!staleGates.has(step));
      return updated;
    }));
  };

  const addProject = async (project: Project, files: File[]) => {
    if (!storageReady) {
      setProjects((current) => [...current, project]);
      setId(projects.length);
      create(false);
      go('Обзор');
      return;
    }
    setSaveStatus('Создаём проект…');
    try {
      const saved: PersistedProject = await createProject(project, files);
      revisions.current.set(saved.id, saved.revision);
      sourceCounts.current.set(saved.id, saved.sources.length);
      setProjects((current) => [...current, saved]);
      setId(projectState.current.length);
      create(false);
      go('Обзор');
      setSaveStatus('Проект и исходные материалы сохранены');
    } catch (error) {
      setSaveStatus(error instanceof Error ? `Не удалось создать проект: ${error.message}` : 'Не удалось создать проект');
    }
  };
  const go = (page: string) => {
    setScreen(page);
    setMenu(false);
    document.querySelector('main')?.scrollTo(0, 0);
  };
  const props = { p, change, go, screen };
  const section = sections.find(item => item.pages.includes(screen)) ?? sections[0];
  const counts: Record<string, number> = {
    Документы: p.sources.length,
    Вопросы: openCount(p),
    Решения: p.decisions?.length ?? 0,
    Требования: p.req.length,
    Приёмка: p.checks?.length ?? 0,
    Смета: p.rows.length,
    Руководство: p.chapters.length,
    Снимки: p.chapters.filter((c) => c.pending).length,
  };
  return (
    <div className="app">
      <aside
        id="main-navigation"
        ref={navigation}
        aria-label="Навигация по проектам и экранам"
        className={menu ? 'show' : ''}
      >
        <div className="brand">
          <Layers size={19} /> PM Toolkit
        </div>
        <div className="navLabel">Проекты</div>
        <div className="projectList">
          {projects.map((item, i) => (
            <button
              key={i}
              className="project"
              aria-pressed={id === i}
              onClick={() => {
                setId(i);
                go('Обзор');
              }}
            >
              {item.name}
              <small>{projectLine(item)}</small>
            </button>
          ))}
        </div>
        <button className="menu" onClick={() => create(true)}>
          <Plus size={15} />
          Новый проект
        </button>
        <div className="navLabel">Работа с проектом</div>
        {sections.map(item => {
          const Icon = item.icon;
          return (
              <button key={item.title} className="menu" aria-pressed={section === item} onClick={() => go(item.home)}>
                <Icon size={15} />
                {item.title}
              </button>
          );
        })}
      </aside>
      {menu && (
        <button
          aria-label="Закрыть меню"
          className="shade"
          onClick={() => {
            setMenu(false);
            menuButton.current?.focus();
          }}
        />
      )}
      <div className="workspace">
        <header>
          <button
            ref={menuButton}
            className="mobile"
            aria-label="Меню"
            aria-expanded={menu}
            aria-controls="main-navigation"
            onClick={() => setMenu(true)}
          >
            <Menu />
          </button>
          <div>
            <b>{p.name}</b>
            <small>
              Проект {id + 1} · {plural(openCount(p), 'открытый вопрос', 'открытых вопроса', 'открытых вопросов')} ·{' '}
              {plural(p.sources.length, 'материал', 'материала', 'материалов')}
            </small>
          </div>
          <Search key={p.id || id} p={p} go={go} />
        </header>
        <main key={id + screen} className={screen === 'Доска' ? 'board' : ''}>
          <nav className="section-nav" aria-label={`Раздел ${section.title}`}>
            {section.pages.length > 1 && section.pages.map(page => <button key={page} aria-current={page === screen ? 'page' : undefined} onClick={() => go(page)}>{screenLabel(page)}{counts[page] > 0 && <small>{counts[page]}</small>}</button>)}
          </nav>
          <h1>{screenLabel(screen)}</h1>
          {screen === 'Обзор' ? <Overview {...props} /> : screen === 'Доска' ? (
            <Board {...props} />
          ) : screen === 'Рабочий день' ? (
            <Workday {...props} />
          ) : screen === 'Инструменты' ? (
            <Tools {...props} />
          ) : screen === 'Входные данные' ? (
            <Sources {...props} />
          ) : screen === 'Вопросы' ? (
            <Questions {...props} />
          ) : screen === 'Решения' ? (
            <Decisions {...props} />
          ) : screen === 'Приёмка' ? (
            <Acceptance key={p.id || id} {...props} />
          ) : screen === 'Смета' ? (
            <Estimate key={p.id || id} {...props} />
          ) : ['Руководство', 'Изменения', 'Снимки'].includes(screen) ? (
            <Guide {...props} />
          ) : (
            <Research {...props} />
          )}
        </main>
        <footer role="status">{saveStatus}</footer>
      </div>
      <Modal
        title="Новый проект"
        opened={creating}
        onClose={() => create(false)}
        size="lg"
        closeButtonProps={{ 'aria-label': 'Закрыть' }}
      >
        <ProjectForm
          save={(project, files) => void addProject(project, files)}
        />
      </Modal>
    </div>
  );
}
createRoot(document.getElementById('root')!).render(
  <MantineProvider
    forceColorScheme="dark"
    theme={{ primaryColor: 'blue', fontFamily: 'system-ui, sans-serif', defaultRadius: 'md' }}
  >
    <App />
  </MantineProvider>,
);
