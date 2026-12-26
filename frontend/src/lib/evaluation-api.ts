export type Page<T> = { items: T[]; next_cursor: string | null };
import { csrfToken } from './csrf';
import { ApiError, normalizeError } from './api';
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
  submission_id: string | null;
  assignment_id: string;
  neutral_label: string;
  status: string;
  rubric: { id: string; name: string; version: number };
  updated_at: string;
};

export function retryDelay(header: string | null, fallback: number): number {
  if (!header) return fallback;
  const seconds = Number(header);
  const delay =
    Number.isFinite(seconds) && seconds >= 0
      ? seconds * 1000
      : Date.parse(header) - Date.now();
  return Number.isFinite(delay) ? Math.min(Math.max(delay, 0), 2000) : fallback;
}

export async function evaluationRequest<T>(
  tenantId: string,
  path: string,
  init?: RequestInit,
): Promise<T> {
  const method = init?.method?.toUpperCase() ?? 'GET';
  const headers = new Headers(init?.headers);
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method))
    headers.set('x-csrf-token', await csrfToken());
  const url = `/api/evaluation/${encodeURIComponent(tenantId)}/${path}`;
  const safe = method === 'GET' || method === 'HEAD';
  let response: Response;
  for (let attempt = 0; ; attempt++) {
    try {
      response = await fetch(url, {
        credentials: 'same-origin',
        cache: 'no-store',
        ...init,
        headers,
      });
    } catch {
      if (safe && attempt < 2) {
        await new Promise((resolve) => setTimeout(resolve, 200 * 2 ** attempt));
        continue;
      }
      console.error('Evaluation API failure', {
        operation: method,
        category: 'network',
      });
      throw new ApiError('network');
    }
    if (
      safe &&
      attempt < 2 &&
      (response.status === 429 || response.status >= 500)
    ) {
      const delay =
        response.status === 429
          ? retryDelay(response.headers.get('retry-after'), 200 * 2 ** attempt)
          : 200 * 2 ** attempt;
      await new Promise((resolve) => setTimeout(resolve, delay));
      continue;
    }
    break;
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const error = normalizeError(response.status);
    error.code =
      typeof data?.error?.code === 'string' ? data.error.code : undefined;
    error.requestId = response.headers.get('x-request-id') ?? undefined;
    if (response.status === 429)
      error.retryAfter = retryDelay(response.headers.get('retry-after'), 0);
    const log = response.status >= 500 ? console.error : console.warn;
    log('Evaluation API failure', {
      operation: method,
      status: response.status,
      category: error.kind,
      requestId: error.requestId,
    });
    throw error;
  }
  return response.json() as Promise<T>;
}

export async function evaluationAllPages<T>(
  tenantId: string,
  path: string,
): Promise<T[]> {
  const items: T[] = [];
  let cursor: string | null = null;
  do {
    const separator = path.includes('?') ? '&' : '?';
    const page: Page<T> = await evaluationRequest<Page<T>>(
      tenantId,
      `${path}${separator}limit=100${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`,
    );
    items.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  return items;
}

export async function evaluationAllOffsetPages<T>(
  tenantId: string,
  path: string,
): Promise<T[]> {
  const items: T[] = [];
  let offset = 0;
  for (;;) {
    const page = await evaluationRequest<Page<T>>(
      tenantId,
      `${path}?limit=100&offset=${offset}`,
    );
    items.push(...page.items);
    if (!page.next_cursor) return items;
    offset += page.items.length;
  }
}

export function jsonRequest(
  method: 'POST' | 'PUT',
  body: unknown,
  key?: string,
): RequestInit {
  return {
    method,
    headers: {
      'content-type': 'application/json',
      ...(key ? { 'Idempotency-Key': key } : {}),
    },
    body: JSON.stringify(body),
  };
}
