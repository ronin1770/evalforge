export type Page<T> = { items: T[]; next_cursor: string | null };
import { csrfToken } from './csrf';
export type Task = {
  id: string;
  assignment_id: string;
  response_id: string;
  reviewer_id: string;
  state: string;
  neutral_label: string;
  presentation_ordinal: number;
};
export type Assignment = {
  id: string;
  run_id: string;
  rubric_version_id: string;
  status: string;
  revision: number;
  task_count: number;
  submitted_count: number;
  created_at: string;
  tasks?: Task[];
};
export type QueueItem = {
  task_id: string;
  assignment_id: string;
  neutral_label: string;
  status: string;
  rubric: { id: string; name: string; version: number };
  updated_at: string;
};

export async function evaluationRequest<T>(
  tenantId: string,
  path: string,
  init?: RequestInit,
): Promise<T> {
  const method = init?.method?.toUpperCase() ?? 'GET';
  const headers = new Headers(init?.headers);
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method))
    headers.set('x-csrf-token', await csrfToken());
  const response = await fetch(
    `/api/evaluation/${encodeURIComponent(tenantId)}/${path}`,
    { credentials: 'same-origin', cache: 'no-store', ...init, headers },
  );
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(data?.detail?.message ?? data?.detail ?? `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

export async function evaluationAllPages<T>(tenantId: string, path: string): Promise<T[]> {
  const items: T[] = [];
  let cursor: string | null = null;
  do {
    const separator = path.includes('?') ? '&' : '?';
    const page: Page<T> = await evaluationRequest<Page<T>>(
      tenantId, `${path}${separator}limit=100${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`,
    );
    items.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  return items;
}

export function jsonRequest(method: 'POST' | 'PUT', body: unknown, key?: string): RequestInit {
  return {
    method,
    headers: {
      'content-type': 'application/json',
      ...(key ? { 'Idempotency-Key': key } : {}),
    },
    body: JSON.stringify(body),
  };
}
