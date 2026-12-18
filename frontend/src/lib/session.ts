import type { MembershipsResponse } from './tenant';
export type SessionState =
  | { status: 'unknown' }
  | {
      status: 'authenticated';
      userId: string;
      memberships: MembershipsResponse;
    }
  | { status: 'unauthenticated' };
// Future BFF adapter: FastAPI login/refresh/logout return JSON tokens. Store both server-side,
// keyed by an opaque HttpOnly Secure SameSite cookie. Validate origin/CSRF on mutations.
// No session implementation or implicit authenticated fallback is provided in P3-02.
export async function getSession(): Promise<SessionState> {
  return { status: 'unknown' };
}
