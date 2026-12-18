import type { MembershipsResponse } from './tenant';
import { cookies } from 'next/headers';
import { internalApiOrigin } from './api';
export type SessionState =
  | { status: 'unknown' }
  | {
      status: 'authenticated';
      userId: string;
      memberships: MembershipsResponse;
    }
  | { status: 'unauthenticated' };
// Browser sessions use an opaque HttpOnly cookie and server-side refresh records.
export async function getSession(): Promise<SessionState> {
  const cookie = (await cookies()).toString();
  if (!cookie.includes('__Host-evalforge_session='))
    return { status: 'unauthenticated' };
  try {
    const response = await fetch(
      `${internalApiOrigin()}/api/v1/auth/web/me/tenants`,
      {
        headers: { cookie },
        cache: 'no-store',
      },
    );
    if (response.status === 401) return { status: 'unauthenticated' };
    if (!response.ok) return { status: 'unknown' };
    const data = (await response.json()) as MembershipsResponse & {
      user_id: string;
    };
    return {
      status: 'authenticated',
      userId: data.user_id,
      memberships: { items: data.items },
    };
  } catch {
    return { status: 'unknown' };
  }
}
