import { beforeEach, expect, it, vi } from 'vitest';
import { GET } from '../app/api/overview/[tenantId]/[resource]/route';
import { getSession } from '../lib/session';

vi.mock('../lib/session', () => ({ getSession: vi.fn() }));
vi.mock('../lib/api', () => ({ internalApiOrigin: () => 'http://backend' }));
vi.mock('next/headers', () => ({
  cookies: async () => ({ toString: () => '__Host-evalforge_session=opaque' }),
}));

const tenantId = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';
const otherTenant = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
const session = vi.mocked(getSession);
const request = (query = '') =>
  ({
    nextUrl: new URL(
      `http://localhost/api/overview/${tenantId}/summary${query}`,
    ),
  }) as Parameters<typeof GET>[0];
const context = (id = tenantId, resource = 'summary') => ({
  params: Promise.resolve({ tenantId: id, resource }),
});

beforeEach(() => {
  vi.restoreAllMocks();
  session.mockResolvedValue({
    status: 'authenticated',
    userId: 'user',
    memberships: {
      items: [
        {
          tenant_id: tenantId,
          tenant_name: 'A',
          role: 'viewer',
          status: 'active',
        },
      ],
    },
  });
});

it('rejects another tenant before contacting the backend', async () => {
  const upstream = vi.spyOn(globalThis, 'fetch');
  expect((await GET(request(), context(otherTenant))).status).toBe(403);
  expect(upstream).not.toHaveBeenCalled();
});

it('forwards an authorized viewer request with the session cookie', async () => {
  const upstream = vi
    .spyOn(globalThis, 'fetch')
    .mockResolvedValue(
      new Response('{"items":[]}', {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    );
  const response = await GET(
    request('?limit=10'),
    context(tenantId, 'activity'),
  );
  expect(response.status).toBe(200);
  expect(upstream).toHaveBeenCalledWith(
    `http://backend/api/v1/tenants/${tenantId}/overview/activity?limit=10`,
    expect.objectContaining({
      headers: { cookie: '__Host-evalforge_session=opaque' },
      cache: 'no-store',
    }),
  );
});

it('rejects expired sessions', async () => {
  session.mockResolvedValue({ status: 'unauthenticated' });
  expect((await GET(request(), context())).status).toBe(401);
});
