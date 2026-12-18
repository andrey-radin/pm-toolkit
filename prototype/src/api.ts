import type { PersistedProject, Project, Source } from './project';

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function jsonRequest<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new ApiError(typeof body?.detail === 'string' ? body.detail : `Ошибка запроса (${response.status})`, response.status);
  }
  return response.json() as Promise<T>;
}

export type GuideRelease = {
  id: string;
  revision: number;
  created_at: string;
  chapters: number;
  files: Record<'docx' | 'pdf', { sha256: string; size: number }>;
  notes: string[];
};

const projectUrl = (id: string) => `/api/projects/${encodeURIComponent(id)}`;

export const listGuideReleases = (id: string) =>
  jsonRequest<GuideRelease[]>(`${projectUrl(id)}/guide-releases`);

export const createGuideRelease = (id: string, revision: number) =>
  jsonRequest<GuideRelease>(`${projectUrl(id)}/guide-releases`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_revision: revision }),
  });

// Compare the local fields; the server may add canonical source metadata.
function containsState(saved: unknown, local: unknown): boolean {
  if (Array.isArray(local)) return Array.isArray(saved) && saved.length === local.length && local.every((item, i) => containsState(saved[i], item));
  if (local && typeof local === 'object') {
    return !!saved && typeof saved === 'object' && Object.entries(local).every(([key, value]) =>
      containsState((saved as Record<string, unknown>)[key], value));
  }
  return saved === local;
}

export async function waitForGuideSave(project: Project, signal: AbortSignal): Promise<number> {
  const local = cleanProject(project);
  for (const key of ['revision', 'updatedAt', 'createdAt']) delete local[key];
  for (let attempt = 0; attempt < 20; attempt += 1) {
    signal.throwIfAborted();
    const saved = await jsonRequest<PersistedProject>(projectUrl(project.id), { signal });
    if (containsState(saved, local)) return saved.revision;
    await new Promise<void>((resolve) => window.setTimeout(resolve, 300));
  }
  throw new Error('Изменения ещё не сохранены. Дождитесь автосохранения и повторите выпуск.');
}

export async function downloadGuideRelease(id: string, releaseId: string, format: 'docx' | 'pdf') {
  const response = await fetch(`${projectUrl(id)}/guide-releases/${encodeURIComponent(releaseId)}/${format}`);
  if (!response.ok) throw new ApiError(`Не удалось скачать ${format.toUpperCase()} (${response.status})`, response.status);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = `Руководство-${releaseId}.${format}`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const getModelStatus = () => jsonRequest<{ configured: boolean }>('/api/model-status');

export type ModelAttempt = {
  id: string;
  project_id: string;
  task_id: string;
  provider: string;
  model: string;
  prompt_version: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_amount: number | null;
  currency: string | null;
  cost_complete: boolean;
  error_code: string | null;
};

export type ModelRunResult = {
  text: string;
  usage: Pick<ModelAttempt, 'input_tokens' | 'output_tokens' | 'cost_amount' | 'currency'>;
  provider: string;
  model: string;
  prompt_version: string;
  finish_reason: string | null;
};

export const listModelAttempts = (id: string) =>
  jsonRequest<ModelAttempt[]>(`${projectUrl(id)}/model-attempts`);

export const runModel = (id: string, text: string, taskId?: string) =>
  jsonRequest<ModelRunResult>(`${projectUrl(id)}/model-runs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, ...(taskId ? { task_id: taskId } : {}) }),
  });

function cleanProject(project: Project): Record<string, unknown> {
  const value = JSON.parse(
    JSON.stringify(project, (key, item) => (key === 'file' ? undefined : item)),
  ) as Record<string, unknown>;
  return value;
}

export async function listProjects(): Promise<PersistedProject[]> {
  return jsonRequest<PersistedProject[]>('/api/projects');
}

export async function createProject(project: Project, files: File[]): Promise<PersistedProject> {
  const form = new FormData();
  form.set('state', JSON.stringify(cleanProject(project)));
  files.forEach((file) => form.append('files', file, file.name));
  return jsonRequest<PersistedProject>('/api/projects', { method: 'POST', body: form });
}

export async function saveProject(
  project: Project,
  expectedRevision: number,
): Promise<PersistedProject> {
  return jsonRequest<PersistedProject>(`/api/projects/${encodeURIComponent(project.id)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_revision: expectedRevision, state: cleanProject(project) }),
  });
}

export async function addSource(
  projectId: string,
  expectedRevision: number,
  source: Source,
): Promise<PersistedProject> {
  const form = new FormData();
  form.set('expected_revision', String(expectedRevision));
  form.set('kind', source.kind);
  form.set('title', source.title);
  form.set('text', source.text);
  if (source.occurredAt) form.set('occurredAt', source.occurredAt);
  if (source.file) form.set('file', source.file, source.file.name);
  return jsonRequest<PersistedProject>(
    `/api/projects/${encodeURIComponent(projectId)}/sources`,
    { method: 'POST', body: form },
  );
}
