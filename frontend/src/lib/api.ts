import { z } from 'zod';
export type ApiErrorKind =
  | 'unauthorized'
  | 'forbidden'
  | 'not_found'
  | 'conflict'
  | 'validation'
  | 'rate_limited'
  | 'server'
  | 'network'
  | 'unknown';
export class ApiError extends Error {
  constructor(
    public kind: ApiErrorKind,
    public status?: number,
    public code?: string,
    public requestId?: string,
    public retryAfter?: number,
  ) {
    super(
      kind === 'network'
        ? 'Connection failed. Try again.'
        : 'Request failed. Try again.',
    );
  }
}
const kinds: Record<number, ApiErrorKind> = {
  401: 'unauthorized',
  403: 'forbidden',
  404: 'not_found',
  409: 'conflict',
  412: 'conflict',
  422: 'validation',
  429: 'rate_limited',
};
export function normalizeError(status: number): ApiError {
  return new ApiError(
    kinds[status] ?? (status >= 500 ? 'server' : 'unknown'),
    status,
  );
}
export function errorMessage(cause: unknown): string {
  if (!(cause instanceof ApiError)) return 'Request failed. Try again.';
  switch (cause.kind) {
    case 'unauthorized':
      return 'Session expired. Please sign in again.';
    case 'forbidden':
      return 'Access denied.';
    case 'not_found':
      return 'This item is missing or inaccessible.';
    case 'conflict':
      return 'This item changed. Reload the server version before trying again.';
    case 'validation':
      return 'The server rejected these values. Check the form and try again.';
    case 'rate_limited':
      return 'Too many requests. Please wait and try again.';
    case 'network':
      return 'Connection failed. Try again.';
    default:
      return 'Service unavailable. Try again.';
  }
}
export function internalApiOrigin(): string {
  const value = process.env.API_INTERNAL_ORIGIN;
  if (!value || !z.string().url().safeParse(value).success)
    throw new Error('API_INTERNAL_ORIGIN must be a URL');
  return value.replace(/\/$/, '');
}
// Server-only transport. The BFF session adapter must supply the access token; callers never receive it.
export async function serverRequest<T>(
  path: string,
  accessToken: string,
  schema: z.ZodType<T>,
  signal?: AbortSignal,
): Promise<T> {
  if (!path.startsWith('/api/v1/'))
    throw new Error('Only versioned API paths are allowed');
  let response: Response;
  try {
    response = await fetch(`${internalApiOrigin()}${path}`, {
      headers: { Authorization: `Bearer ${accessToken}` },
      cache: 'no-store',
      signal,
    });
  } catch {
    throw new ApiError('network');
  }
  if (!response.ok) throw normalizeError(response.status);
  return schema.parse(await response.json());
}
