import { afterEach, expect, it, vi } from 'vitest';
import { NextRequest } from 'next/server';
import { GET, PATCH, POST } from '../app/api/experiments/[...path]/route';

const tenant = '11111111-1111-1111-1111-111111111111';
const id = '22222222-2222-2222-2222-222222222222';
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
const context = (path: string[]) => ({ params: Promise.resolve({ path }) });

it('forwards browser cookie and CSRF token on creation without a bearer token', async () => {
  vi.stubEnv('API_INTERNAL_ORIGIN', 'https://internal.example');
  const fetchMock = vi
    .fn()
    .mockResolvedValue(new Response('{}', { status: 201 }));
  vi.stubGlobal('fetch', fetchMock);
  const request = new NextRequest(
    `https://app.example/api/experiments/${tenant}/experiments`,
    {
      method: 'POST',
      headers: {
        origin: 'https://app.example',
        'content-type': 'application/json',
        cookie: 'session=opaque',
        'x-csrf-token': 'csrf',
      },
      body: '{}',
    },
  );
  expect((await POST(request, context([tenant, 'experiments']))).status).toBe(
    201,
  );
  const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
  expect(url).toBe(
    `https://internal.example/api/v1/tenants/${tenant}/experiments`,
  );
  expect(init.headers).toMatchObject({
    cookie: 'session=opaque',
    'x-csrf-token': 'csrf',
  });
  expect(
    (init.headers as Record<string, string>).authorization,
  ).toBeUndefined();
});

it('restricts routes and rejects cross-origin creation', async () => {
  const base = `https://app.example/api/experiments/${tenant}`;
  expect(
    (
      await GET(
        new NextRequest(base),
        context([tenant, 'provider-configurations', id]),
      )
    ).status,
  ).toBe(404);
  expect(
    (
      await GET(
        new NextRequest(base),
        context([tenant, 'experiments', id, 'runs', id, 'unknown']),
      )
    ).status,
  ).toBe(404);
  expect(
    (
      await POST(
        new NextRequest(base, {
          method: 'POST',
          headers: {
            origin: 'https://evil.example',
            'content-type': 'application/json',
          },
          body: '{}',
        }),
        context([tenant, 'experiments']),
      )
    ).status,
  ).toBe(403);
});

it('allows run creation and status reads, and limits PATCH to activation', async () => {
  vi.stubEnv('API_INTERNAL_ORIGIN', 'https://internal.example');
  const fetchMock = vi
    .fn()
    .mockResolvedValue(new Response('{}', { status: 202 }));
  vi.stubGlobal('fetch', fetchMock);
  const base = `https://app.example/api/experiments/${tenant}/experiments/${id}`;
  const headers = {
    origin: 'https://app.example',
    'content-type': 'application/json',
    'x-csrf-token': 'csrf',
    cookie: 'session=opaque',
  };
  expect(
    (
      await POST(
        new NextRequest(`${base}/runs`, {
          method: 'POST',
          headers,
          body: '{}',
        }),
        context([tenant, 'experiments', id, 'runs']),
      )
    ).status,
  ).toBe(202);
  expect(fetchMock.mock.calls[0][0]).toBe(
    `https://internal.example/api/v1/tenants/${tenant}/experiments/${id}/runs`,
  );
  expect(fetchMock.mock.calls[0][1].headers['x-csrf-token']).toBe('csrf');
  expect(
    (
      await GET(
        new NextRequest(`${base}/runs`),
        context([tenant, 'experiments', id, 'runs']),
      )
    ).status,
  ).toBe(202);
  expect(
    (
      await PATCH(
        new NextRequest(base, {
          method: 'PATCH',
          headers,
          body: '{"status":"archived"}',
        }),
        context([tenant, 'experiments', id]),
      )
    ).status,
  ).toBe(400);
  expect(
    (
      await PATCH(
        new NextRequest(base, {
          method: 'PATCH',
          headers,
          body: '{"status":"active"}',
        }),
        context([tenant, 'experiments', id]),
      )
    ).status,
  ).toBe(202);
});

it('forwards paginated combination reads with the browser cookie', async () => {
  vi.stubEnv('API_INTERNAL_ORIGIN', 'https://internal.example');
  const fetchMock = vi
    .fn()
    .mockResolvedValue(new Response('{"items":[]}', { status: 200 }));
  vi.stubGlobal('fetch', fetchMock);
  const path = [tenant, 'experiments', id, 'runs', id, 'combinations'];
  const response = await GET(
    new NextRequest(
      `https://app.example/api/experiments/${path.join('/')}?limit=25&offset=0`,
      {
        headers: { cookie: 'session=opaque' },
      },
    ),
    context(path),
  );
  expect(response.status).toBe(200);
  expect(fetchMock.mock.calls[0][0]).toContain(
    '/combinations?limit=25&offset=0',
  );
  expect(fetchMock.mock.calls[0][1].headers.cookie).toBe('session=opaque');
  expect(fetchMock.mock.calls[0][1].headers.authorization).toBeUndefined();
});
