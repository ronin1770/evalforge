import { ApiError, normalizeError } from './api';
import { csrfToken } from './csrf';
import { retryDelay } from './evaluation-api';

export type Dataset = {
  id: string;
  tenant_id: string;
  name: string;
  description: string | null;
  status: 'active' | 'archived';
  created_at: string;
  updated_at: string;
  archived_at: string | null;
};

export type DatasetItem = {
  id: string;
  dataset_id: string;
  ordinal: number;
  prompt: string;
  context: string | null;
  reference_response: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type ImportIssue = { row?: number; field?: string; message: string };
export type ImportResult = {
  status: 'success' | 'failed';
  total_records: number;
  imported_records: number;
  invalid_records: number;
  errors: ImportIssue[];
  errors_truncated?: boolean;
};

export class DatasetApiError extends ApiError {
  issues: ImportIssue[] = [];
  errorsTruncated = false;
  serverMessage?: string;
}

export async function datasetRequest<T>(
  tenantId: string,
  path: string,
  init: RequestInit = {},
  responseType: 'json' | 'blob' | 'void' = 'json',
): Promise<T> {
  const method = init.method?.toUpperCase() ?? 'GET';
  const headers = new Headers(init.headers);
  if (method !== 'GET') headers.set('x-csrf-token', await csrfToken());
  const url = `/api/datasets/${encodeURIComponent(tenantId)}${path}`;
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
      if (method === 'GET' && attempt < 2) {
        await new Promise((resolve) => setTimeout(resolve, 200 * 2 ** attempt));
        continue;
      }
      console.error('Dataset API failure', {
        operation: method,
        category: 'network',
      });
      throw new DatasetApiError('network');
    }
    if (
      method === 'GET' &&
      attempt < 2 &&
      (response.status === 429 || response.status >= 500)
    ) {
      await new Promise((resolve) =>
        setTimeout(
          resolve,
          response.status === 429
            ? retryDelay(
                response.headers.get('retry-after'),
                200 * 2 ** attempt,
              )
            : 200 * 2 ** attempt,
        ),
      );
      continue;
    }
    break;
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const mapped = normalizeError(response.status);
    const error = new DatasetApiError(mapped.kind, response.status);
    error.code =
      typeof data?.error?.code === 'string' ? data.error.code : undefined;
    error.serverMessage =
      typeof data?.error?.message === 'string' ? data.error.message : undefined;
    error.issues = Array.isArray(data?.errors)
      ? data.errors.filter(
          (issue: unknown): issue is ImportIssue =>
            typeof issue === 'object' &&
            issue !== null &&
            typeof (issue as ImportIssue).message === 'string',
        )
      : [];
    error.errorsTruncated = data?.errors_truncated === true;
    error.requestId = response.headers.get('x-request-id') ?? undefined;
    console.error('Dataset API failure', {
      operation: method,
      status: response.status,
      category: error.kind,
      requestId: error.requestId,
    });
    throw error;
  }
  if (responseType === 'void') return undefined as T;
  if (responseType === 'blob') return (await response.blob()) as T;
  return (await response.json()) as T;
}

export function datasetJson(
  method: 'POST' | 'PATCH',
  data: unknown,
): RequestInit {
  return {
    method,
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(data),
  };
}
