import { afterEach, expect, it, vi } from 'vitest';
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { ExperimentActions } from '../components/experiment-actions';
import { ApiError } from '../lib/api';
import { experimentRequest } from '../lib/experiment-api';

vi.mock('../lib/experiment-api', () => ({ experimentRequest: vi.fn() }));
const request = vi.mocked(experimentRequest);
const experiment = {
  id: 'experiment',
  tenant_id: 'tenant',
  name: 'Trial',
  description: null,
  dataset_id: 'dataset',
  dataset_name: 'Questions',
  status: 'active' as const,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  models: [],
};
const run = {
  id: 'run',
  experiment_id: 'experiment',
  status: 'pending',
  created_at: '2026-01-01T00:00:00Z',
};
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

it('cancels without a request and guards rapid confirmed clicks', async () => {
  const onRunCreated = vi.fn();
  let finish!: (value: unknown) => void;
  request.mockImplementation(async (_tenant, _resource, _path, body) =>
    body === undefined
      ? []
      : new Promise((resolve) => {
          finish = resolve;
        }),
  );
  const confirm = vi
    .spyOn(window, 'confirm')
    .mockReturnValueOnce(false)
    .mockReturnValue(true);
  render(
    <ExperimentActions
      tenantId="tenant"
      experiment={experiment}
      onActivated={vi.fn()}
      onRunCreated={onRunCreated}
    />,
  );
  const button = screen.getByRole('button', { name: 'Run Experiment' });
  await waitFor(() => expect(button.hasAttribute('disabled')).toBe(false));
  fireEvent.click(button);
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.click(button);
  fireEvent.click(button);
  expect(confirm).toHaveBeenCalledTimes(2);
  expect(
    request.mock.calls.filter((call) => call[3] !== undefined),
  ).toHaveLength(1);
  expect(button.hasAttribute('disabled')).toBe(true);
  expect(screen.getByRole('status').textContent).toContain('Working');
  finish(run);
  expect(await screen.findByText(/Run: run · pending/)).toBeTruthy();
  expect(onRunCreated).toHaveBeenCalledWith(run);
  expect(button.hasAttribute('disabled')).toBe(true);
});

it('activates a draft and prevents a second activation', async () => {
  request.mockImplementation(async (_tenant, _resource, _path, body) =>
    body === undefined ? [] : { ...experiment },
  );
  const onActivated = vi.fn();
  render(
    <ExperimentActions
      tenantId="tenant"
      experiment={{ ...experiment, status: 'draft' }}
      onActivated={onActivated}
    />,
  );
  await waitFor(() => expect(request).toHaveBeenCalledTimes(1));
  fireEvent.click(screen.getByRole('button', { name: 'Activate' }));
  await waitFor(() => expect(onActivated).toHaveBeenCalledTimes(1));
  expect(
    screen.getByRole('button', { name: 'Activate' }).hasAttribute('disabled'),
  ).toBe(true);
  expect(request).toHaveBeenCalledWith(
    'tenant',
    'experiments',
    '/experiment',
    { status: 'active' },
    'PATCH',
  );
});

it('keeps the run disabled after an ambiguous network failure', async () => {
  request
    .mockResolvedValueOnce([])
    .mockRejectedValueOnce(new ApiError('network'))
    .mockResolvedValueOnce([]);
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  render(
    <ExperimentActions
      tenantId="tenant"
      experiment={experiment}
      onActivated={vi.fn()}
    />,
  );
  const button = screen.getByRole('button', { name: 'Run Experiment' });
  await waitFor(() => expect(button.hasAttribute('disabled')).toBe(false));
  fireEvent.click(button);
  expect(await screen.findByRole('alert')).toHaveProperty(
    'textContent',
    expect.stringContaining('outcome is unknown'),
  );
  expect(button.hasAttribute('disabled')).toBe(true);
  expect(request).toHaveBeenCalledTimes(3);
});

it('keeps the run disabled while the server reports an active run', async () => {
  request.mockResolvedValueOnce([run]);
  render(
    <ExperimentActions
      tenantId="tenant"
      experiment={experiment}
      onActivated={vi.fn()}
    />,
  );
  expect(await screen.findByText(/Run: run · pending/)).toBeTruthy();
  expect(
    screen
      .getByRole('button', { name: 'Run Experiment' })
      .hasAttribute('disabled'),
  ).toBe(true);
});

it('checks later run pages for an older active execution', async () => {
  const completed = Array.from({ length: 100 }, (_, index) => ({
    ...run,
    id: `completed-${index}`,
    status: 'completed',
  }));
  request.mockResolvedValueOnce(completed).mockResolvedValueOnce([run]);
  render(
    <ExperimentActions
      tenantId="tenant"
      experiment={experiment}
      onActivated={vi.fn()}
    />,
  );
  expect(await screen.findByText(/Run: run · pending/)).toBeTruthy();
  expect(request.mock.calls[1][2]).toContain('offset=100');
  expect(
    screen
      .getByRole('button', { name: 'Run Experiment' })
      .hasAttribute('disabled'),
  ).toBe(true);
});

it('shows an active-run conflict and refreshes status', async () => {
  request
    .mockResolvedValueOnce([])
    .mockRejectedValueOnce(
      new ApiError('conflict', 409, 'experiment_run_active'),
    )
    .mockResolvedValueOnce([run]);
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  render(
    <ExperimentActions
      tenantId="tenant"
      experiment={experiment}
      onActivated={vi.fn()}
    />,
  );
  const button = screen.getByRole('button', { name: 'Run Experiment' });
  await waitFor(() => expect(button.hasAttribute('disabled')).toBe(false));
  fireEvent.click(button);
  expect(await screen.findByRole('alert')).toHaveProperty(
    'textContent',
    expect.stringContaining('already pending'),
  );
  expect(await screen.findByText(/Run: run · pending/)).toBeTruthy();
  expect(button.hasAttribute('disabled')).toBe(true);
});

it('refreshes an active run before enabling another trigger', async () => {
  vi.spyOn(document, 'hidden', 'get').mockReturnValue(false);
  request
    .mockResolvedValueOnce([run])
    .mockResolvedValueOnce({ ...run, status: 'completed' });
  let tick!: () => void;
  vi.spyOn(window, 'setInterval').mockImplementation((callback) => {
    tick = callback as () => void;
    return 1 as never;
  });
  vi.spyOn(window, 'clearInterval').mockImplementation(() => {});
  render(
    <ExperimentActions
      tenantId="tenant"
      experiment={experiment}
      onActivated={vi.fn()}
    />,
  );
  expect(await screen.findByText(/Run: run · pending/)).toBeTruthy();
  await act(async () => {
    tick();
    await Promise.resolve();
  });
  expect(screen.getByText(/Run: run · completed/)).toBeTruthy();
  expect(
    screen
      .getByRole('button', { name: 'Run Experiment' })
      .hasAttribute('disabled'),
  ).toBe(false);
});
