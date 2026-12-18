import type { Role } from './project';

export type TrackerTask = {
  version: number; row: number; role: Role; number: string;
  scope: string; decision: string; acceptance: string;
  actual: number | null; remaining: number | null;
};

export function taskTotals(plan: number, tasks: TrackerTask[]) {
  const total = (field: 'actual' | 'remaining') => {
    if (!tasks.length || tasks.some(task => task[field] == null)) return null;
    return tasks.reduce((sum, task) => sum + Math.round(task[field]! * 100), 0);
  };
  const actual = total('actual');
  const remaining = total('remaining');
  const budget = Math.round(plan * 100);
  const delta = actual == null ? null : actual - budget;
  return {
    actual: actual == null ? null : actual / 100,
    delta: delta == null ? null : delta / 100,
    percent: delta == null || !budget ? null : Math.round(delta * 10000 / budget) / 100,
    forecast: actual == null || remaining == null ? null : (actual + remaining) / 100,
  };
}
