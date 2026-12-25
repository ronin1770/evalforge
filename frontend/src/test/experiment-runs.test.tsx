import { afterEach, expect, it, vi } from 'vitest';
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { ExperimentRuns } from '../components/experiment-runs';
import { experimentRequest } from '../lib/experiment-api';

vi.mock('../lib/experiment-api', () => ({ experimentRequest: vi.fn() }));
const request = vi.mocked(experimentRequest);
const experiment = {
  id: 'exp',
  tenant_id: 'tenant',
  name: 'Trial',
  description: null,
  dataset_id: 'data',
  dataset_name: 'Questions',
  status: 'active' as const,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  models: [],
};
const run = {
  id: 'run',
  experiment_id: 'exp',
  status: 'running' as const,
  created_at: '2026-01-01T00:00:00Z',
  started_at: '2026-01-01T00:00:01Z',
  completed_at: null,
  total_combinations: 2,
  completed_combinations: 1,
  successful_combinations: 0,
  failed_combinations: 1,
  failure_summary: null,
};
const summary = {
  dataset_item_count: 1,
  input_tokens: null,
  output_tokens: null,
  total_tokens: null,
  models: [
    {
      experiment_model_id: 'model-a',
      provider_configuration_id: 'config',
      provider_name: 'OpenAI',
      model_name: 'A',
    },
  ],
};
const item = {
  dataset_item_id: 'source',
  experiment_run_item_id: 'snapshot',
  ordinal: 0,
  prompt: 'Original prompt',
  context: 'Original context',
  reference_response: 'Reference',
  experiment_model_id: 'model-a',
  experiment_run_model_id: 'snapshot-model',
  provider_configuration_id: 'config',
  provider_name: 'OpenAI',
  model_name: 'A',
  status: 'failed',
  response_text: null,
  input_tokens: null,
  output_tokens: null,
  total_tokens: null,
  attempt_count: 2,
  error_code: 'timeout',
  error_message: 'The model request timed out.',
};
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.restoreAllMocks();
});

it('shows persisted progress and snapshot based failed combinations with filters', async () => {
  request.mockImplementation(async (_tenant, _resource, path) => {
    if (path?.endsWith('/summary')) return summary;
    if (path?.includes('/combinations?'))
      return { items: [item], total: 1, limit: 25, offset: 0 };
    if (path?.endsWith('/run')) return run;
    return { items: [run], total: 1, limit: 25, offset: 0 };
  });
  render(
    <ExperimentRuns
      tenantId="tenant"
      experiment={experiment}
      selectedId="run"
    />,
  );
  expect(await screen.findByText('Progress: 50%')).toBeTruthy();
  fireEvent.click(screen.getByRole('tab', { name: 'Results' }));
  expect(await screen.findByText('Prompt: Original prompt')).toBeTruthy();
  expect(screen.getByText('Context: Original context')).toBeTruthy();
  expect(screen.getByText('Reference: Reference')).toBeTruthy();
  expect(screen.getByText(/Attempts: 2/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Status'), {
    target: { value: 'failed' },
  });
  await waitFor(() =>
    expect(
      request.mock.calls.some((call) =>
        String(call[2]).includes('status=failed'),
      ),
    ).toBe(true),
  );
  fireEvent.click(screen.getByRole('tab', { name: 'Errors' }));
  await waitFor(() =>
    expect(
      request.mock.calls.filter((call) =>
        String(call[2]).includes('status=failed'),
      ).length,
    ).toBeGreaterThan(1),
  );
});

it('does not overlap active polling requests and stops after terminal state', async () => {
  let finish!: (value: { status: string }) => void;
  let detailCalls = 0;
  request.mockImplementation(async (_tenant, _resource, path) => {
    if (path?.endsWith('/summary')) return summary;
    if (path?.endsWith('/run')) {
      detailCalls++;
      if (detailCalls === 1) return run;
      return new Promise((resolve) => {
        finish = resolve;
      });
    }
    return { items: [run], total: 1, limit: 25, offset: 0 };
  });
  vi.spyOn(document, 'hidden', 'get').mockReturnValue(false);
  let tick!: () => void;
  vi.spyOn(window, 'setInterval').mockImplementation((callback) => {
    tick = callback as () => void;
    return 1 as never;
  });
  vi.spyOn(window, 'clearInterval').mockImplementation(() => {});
  render(
    <ExperimentRuns
      tenantId="tenant"
      experiment={experiment}
      selectedId="run"
    />,
  );
  await screen.findByText('Progress: 50%');
  await act(async () => {
    tick();
    await Promise.resolve();
  });
  await act(async () => {
    tick();
    await Promise.resolve();
  });
  expect(detailCalls).toBe(2);
  await act(async () => {
    finish({ ...run, status: 'completed' });
  });
  expect(screen.getByText(/Run status: completed/)).toBeTruthy();
});

it('keeps the newer run state when an older request finishes later', async () => {
  let finishOld!: (value: typeof run) => void;
  let detailCalls = 0;
  request.mockImplementation(async (_tenant, _resource, path) => {
    if (path?.endsWith('/summary')) return summary;
    if (path?.endsWith('/run')) {
      detailCalls++;
      if (detailCalls === 1)
        return new Promise((resolve) => {
          finishOld = resolve;
        });
      return { ...run, status: 'completed' };
    }
    return { items: [run], total: 1, limit: 25, offset: 0 };
  });
  render(
    <ExperimentRuns
      tenantId="tenant"
      experiment={experiment}
      selectedId="run"
    />,
  );
  await waitFor(() => expect(detailCalls).toBe(1));
  fireEvent.click(screen.getByRole('button', { name: 'Refresh' }));
  expect(await screen.findByText(/Run status: completed/)).toBeTruthy();
  await act(async () => {
    finishOld(run);
  });
  expect(screen.getByText(/Run status: completed/)).toBeTruthy();
});
