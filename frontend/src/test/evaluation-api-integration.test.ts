import { afterEach, expect, it, vi } from 'vitest';
import { ApiError, errorMessage, normalizeError } from '../lib/api';
import { evaluationRequest, retryDelay } from '../lib/evaluation-api';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it('maps stale preconditions to a conflict and keeps validation distinct', () => {
  expect(normalizeError(412).kind).toBe('conflict');
  expect(normalizeError(422).kind).toBe('validation');
  expect(errorMessage(new ApiError('unauthorized'))).toContain('sign in');
  expect(retryDelay('3', 100)).toBe(2000);
  expect(retryDelay(null, 100)).toBe(100);
});

it('preserves status and code from a failed tenant request', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          error: { code: 'stale_revision', message: 'Draft changed' },
        }),
        { status: 412 },
      ),
    ),
  );
  const log = vi.spyOn(console, 'error').mockImplementation(() => {});
  await expect(
    evaluationRequest('tenant', 'evaluation-queue/tasks'),
  ).rejects.toMatchObject({
    kind: 'conflict',
    status: 412,
    code: 'stale_revision',
  });
  expect(log).toHaveBeenCalledWith(
    'Evaluation API failure',
    expect.objectContaining({ status: 412 }),
  );
  log.mockRestore();
});

it('retries safe reads but never retries a failed mutation', async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(new Response('{}', { status: 503 }))
    .mockResolvedValueOnce(new Response('{"ok":true}', { status: 200 }));
  vi.stubGlobal('fetch', fetchMock);
  expect(await evaluationRequest<{ ok: boolean }>('tenant', 'rubrics')).toEqual(
    { ok: true },
  );
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it('does not retry a failed submission', async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(
      new Response('{"csrf_token":"token"}', { status: 200 }),
    )
    .mockResolvedValueOnce(new Response('{}', { status: 503 }));
  vi.stubGlobal('fetch', fetchMock);
  const log = vi.spyOn(console, 'error').mockImplementation(() => {});
  await expect(
    evaluationRequest('tenant', 'evaluation-queue/tasks/id/submissions', {
      method: 'POST',
    }),
  ).rejects.toMatchObject({ kind: 'server', status: 503 });
  expect(fetchMock).toHaveBeenCalledTimes(2);
  log.mockRestore();
});
