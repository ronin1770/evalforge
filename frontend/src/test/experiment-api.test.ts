import { afterEach, expect, it, vi } from 'vitest';
import { allConfigurations, experimentRequest } from '../lib/experiment-api';

const tenant = '11111111-1111-1111-1111-111111111111';
afterEach(() => vi.unstubAllGlobals());

it('uses the browser CSRF flow and sends only the selected IDs', async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(new Response('{"csrf_token":"csrf"}'))
    .mockResolvedValueOnce(new Response('{"id":"saved"}', { status: 201 }));
  vi.stubGlobal('fetch', fetchMock);
  await experimentRequest(tenant, 'experiments', '', {
    name: 'Trial',
    dataset_id: 'dataset',
    provider_configuration_ids: ['one', 'two'],
  });
  expect(fetchMock.mock.calls[0][0]).toBe('/api/auth/csrf');
  expect(fetchMock.mock.calls[1][0]).toBe(
    `/api/experiments/${tenant}/experiments`,
  );
  const request = fetchMock.mock.calls[1][1] as RequestInit;
  expect(request.credentials).toBe('same-origin');
  expect(new Headers(request.headers).get('x-csrf-token')).toBe('csrf');
  expect(JSON.parse(request.body as string).provider_configuration_ids).toEqual(
    ['one', 'two'],
  );
  expect(new Headers(request.headers).has('authorization')).toBe(false);
});

it('uses the same CSRF flow for activation', async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(new Response('{"csrf_token":"csrf"}'))
    .mockResolvedValueOnce(new Response('{"status":"active"}'));
  vi.stubGlobal('fetch', fetchMock);
  await experimentRequest(
    tenant,
    'experiments',
    '/experiment',
    { status: 'active' },
    'PATCH',
  );
  expect(fetchMock.mock.calls[1][1].method).toBe('PATCH');
  expect(
    new Headers(fetchMock.mock.calls[1][1].headers).get('x-csrf-token'),
  ).toBe('csrf');
});

it('paginates configuration records and excludes inactive or model-less options', async () => {
  const first = Array.from({ length: 100 }, (_, index) => ({
    id: String(index),
    name: `Name ${index}`,
    provider: 'openai',
    model: 'model',
    is_active: true,
  }));
  first[0].is_active = false;
  first[1].model = '  ';
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(new Response(JSON.stringify(first)))
    .mockResolvedValueOnce(
      new Response(
        JSON.stringify([
          {
            id: 'last',
            name: 'Last',
            provider: 'openai',
            model: 'model',
            is_active: true,
          },
        ]),
      ),
    );
  vi.stubGlobal('fetch', fetchMock);
  const items = await allConfigurations(tenant);
  expect(items).toHaveLength(99);
  expect(items.some((item) => item.id === 'last')).toBe(true);
  expect(fetchMock.mock.calls[1][0]).toContain('offset=100');
});

it('preserves backend eligibility errors without exposing response data', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: 'provider_configuration_ineligible',
            message: 'secret',
          },
        }),
        { status: 422 },
      ),
    ),
  );
  await expect(experimentRequest(tenant, 'experiments')).rejects.toMatchObject({
    kind: 'validation',
    code: 'provider_configuration_ineligible',
  });
});
