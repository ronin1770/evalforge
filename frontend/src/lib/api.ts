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
  422: 'validation',
  429: 'rate_limited',
};
export function normalizeError(status: number): ApiError {
  return new ApiError(
    kinds[status] ?? (status >= 500 ? 'server' : 'unknown'),
    status,
  );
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
