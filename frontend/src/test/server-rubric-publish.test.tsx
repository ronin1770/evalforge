import { afterEach, expect, it, vi } from 'vitest';
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { ServerRubricApp } from '../components/server-rubric-app';
import {
  evaluationRequest,
  evaluationAllOffsetPages,
} from '../lib/evaluation-api';

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock('../lib/evaluation-api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../lib/evaluation-api')>()),
  evaluationRequest: vi.fn(),
  evaluationAllOffsetPages: vi.fn(),
}));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it('saves edited criteria before publishing the saved revision', async () => {
  const criterion = {
    key: 'quality',
    label: 'Quality',
    kind: 'numeric',
    weight: 1,
    required: true,
    scale: { min: 0, max: 5, step: 1 },
    allow_na: false,
    allow_unable: false,
    require_rationale: false,
    guidance: '',
  };
  const rubric = {
    id: 'rubric',
    name: 'Review',
    description: null,
    revision: 1,
    status: 'draft',
    lifecycle_status: 'active',
    criteria: [criterion],
  };
  vi.mocked(evaluationAllOffsetPages).mockResolvedValue([]);
  vi.mocked(evaluationRequest).mockImplementation(
    async (_tenant, path, init) => {
      if (init?.method === 'PATCH')
        return {
          ...rubric,
          revision: 2,
          criteria: [{ ...criterion, weight: 100 }],
        };
      if (path.endsWith('/publish')) return { id: 'version' };
      return rubric;
    },
  );
  render(<ServerRubricApp tenantId="tenant" role="owner" parts={['rubric']} />);
  await screen.findByText('Draft · revision 1');
  fireEvent.change(screen.getByLabelText('Weight'), {
    target: { value: '100' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Publish saved draft' }));
  await waitFor(() =>
    expect(
      vi
        .mocked(evaluationRequest)
        .mock.calls.some((call) => call[1].endsWith('/publish')),
    ).toBe(true),
  );
  const calls = vi.mocked(evaluationRequest).mock.calls;
  const patch = calls.findIndex((call) => call[2]?.method === 'PATCH');
  const publish = calls.findIndex((call) => call[1].endsWith('/publish'));
  expect(patch).toBeGreaterThanOrEqual(0);
  expect(publish).toBeGreaterThan(patch);
  expect(JSON.parse(calls[patch][2]?.body as string)).toMatchObject({
    expected_revision: 1,
    criteria: [{ weight: 100 }],
  });
  expect(JSON.parse(calls[publish][2]?.body as string)).toEqual({
    expected_revision: 2,
  });
});
