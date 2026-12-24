export async function csrfToken(): Promise<string> {
  const response = await fetch('/api/auth/csrf', { cache: 'no-store' });
  if (!response.ok) throw new Error('Session expired. Please sign in again.');
  const data = (await response.json()) as { csrf_token: string };
  return data.csrf_token;
}
