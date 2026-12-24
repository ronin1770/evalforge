import { ApiError, normalizeError } from './api';
export async function csrfToken(): Promise<string> {
  let response: Response;
  try {
    response = await fetch('/api/auth/csrf', { cache: 'no-store' });
  } catch {
    throw new ApiError('network');
  }
  if (!response.ok) throw normalizeError(response.status);
  const data = (await response.json()) as { csrf_token: string };
  return data.csrf_token;
}
