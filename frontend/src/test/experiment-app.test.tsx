import { afterEach, expect, it, vi } from 'vitest';
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { ExperimentApp } from '../components/experiment-app';
import { experimentRequest, allConfigurations } from '../lib/experiment-api';
import { datasetRequest } from '../lib/dataset-api';

const push = vi.fn();
vi.mock('next/navigation', () => ({ useRouter: () => ({ push }) }));
vi.mock('../lib/experiment-api', () => ({
  experimentRequest: vi.fn(),
  allConfigurations: vi.fn(),
}));
vi.mock('../lib/dataset-api', () => ({ datasetRequest: vi.fn() }));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});
const request = vi.mocked(experimentRequest);
const options = vi.mocked(allConfigurations);
const datasets = vi.mocked(datasetRequest);
const record = {
  id: 'exp',
  tenant_id: 'tenant',
  name: 'Trial',
  description: null,
  dataset_id: 'dataset',
  dataset_name: 'Questions',
  status: 'draft' as const,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  models: [
    {
      id: 'model',
      provider_configuration_id: 'config',
      configuration_name: 'Primary',
      provider: 'openai',
      model_name: 'gpt-test',
    },
  ],
};

it('lists experiments and paginates with backend offsets', async () => {
  request.mockResolvedValue(
    Array.from({ length: 25 }, (_, i) => ({ ...record, id: String(i) })),
  );
  render(<ExperimentApp tenantId="tenant" parts={[]} />);
  await screen.findAllByText('Trial');
  expect(screen.getAllByText(/Models: openai gpt-test/)).toHaveLength(25);
  fireEvent.click(screen.getByRole('button', { name: 'Next' }));
  await waitFor(() =>
    expect(request).toHaveBeenCalledWith(
      'tenant',
      'experiments',
      '?limit=25&offset=25',
    ),
  );
});

it('shows read-only experiment navigation for viewers', async () => {
  request.mockResolvedValue([record]);
  render(<ExperimentApp tenantId="tenant" parts={[]} canManage={false} />);
  await screen.findByText('Trial');
  expect(screen.queryByText('Create Experiment')).toBeNull();
  expect(screen.queryByRole('button', { name: 'Run Experiment' })).toBeNull();
});

it('opens the created run after the existing trigger succeeds', async () => {
  const active = { ...record, status: 'active' as const };
  const created = {
    id: 'run-1',
    experiment_id: 'exp',
    status: 'pending',
    created_at: '2026-01-01T00:00:00Z',
  };
  request.mockImplementation(async (_tenant, _resource, path, body) => {
    if (body !== undefined) return created;
    if (path === '/exp') return active;
    if (path?.includes('/runs/history'))
      return { items: [], total: 0, limit: 25, offset: 0 };
    return [];
  });
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  render(<ExperimentApp tenantId="tenant" parts={['exp']} />);
  const trigger = await screen.findByRole('button', { name: 'Run Experiment' });
  await waitFor(() => expect(trigger.hasAttribute('disabled')).toBe(false));
  fireEvent.click(trigger);
  await waitFor(() =>
    expect(push).toHaveBeenCalledWith('/t/tenant/experiments/exp/runs/run-1'),
  );
});

it('requires fields and submits multiple configuration IDs, then refreshes list', async () => {
  datasets.mockResolvedValue([
    { id: 'dataset', tenant_id: 'tenant', name: 'Questions', status: 'active' },
  ] as never);
  options.mockResolvedValue([
    {
      id: 'first',
      name: 'First',
      provider: 'openai',
      model: 'one',
      is_active: true,
    },
    {
      id: 'second',
      name: 'Second',
      provider: 'google',
      model: 'two',
      is_active: true,
    },
  ]);
  request.mockResolvedValueOnce(record).mockResolvedValueOnce([record]);
  render(<ExperimentApp tenantId="tenant" parts={['new']} />);
  await screen.findByText(/First · one/);
  fireEvent.click(screen.getByRole('button', { name: 'Create' }));
  fireEvent.change(screen.getByLabelText('Name'), {
    target: { value: 'Trial' },
  });
  fireEvent.change(screen.getByLabelText('Dataset'), {
    target: { value: 'dataset' },
  });
  fireEvent.click(screen.getByLabelText(/First · one/));
  fireEvent.click(screen.getByLabelText(/Second · two/));
  fireEvent.click(screen.getByRole('button', { name: 'Create' }));
  await waitFor(() =>
    expect(request).toHaveBeenCalledWith('tenant', 'experiments', '', {
      name: 'Trial',
      description: null,
      dataset_id: 'dataset',
      provider_configuration_ids: ['first', 'second'],
    }),
  );
  await waitFor(() =>
    expect(push).toHaveBeenCalledWith('/t/tenant/experiments'),
  );
  expect(request).toHaveBeenCalledWith(
    'tenant',
    'experiments',
    '?limit=25&offset=0',
  );
});

it('shows backend availability failure and reloads options', async () => {
  datasets.mockResolvedValue([
    { id: 'dataset', tenant_id: 'tenant', name: 'Questions', status: 'active' },
  ] as never);
  options.mockResolvedValue([
    {
      id: 'first',
      name: 'First',
      provider: 'openai',
      model: 'one',
      is_active: true,
    },
  ]);
  request.mockRejectedValue({ code: 'provider_configuration_ineligible' });
  render(<ExperimentApp tenantId="tenant" parts={['new']} />);
  await screen.findByText(/First · one/);
  fireEvent.change(screen.getByLabelText('Name'), {
    target: { value: 'Trial' },
  });
  fireEvent.change(screen.getByLabelText('Dataset'), {
    target: { value: 'dataset' },
  });
  fireEvent.click(screen.getByLabelText(/First · one/));
  fireEvent.click(screen.getByRole('button', { name: 'Create' }));
  expect(await screen.findByRole('alert')).toHaveProperty(
    'textContent',
    expect.stringContaining('no longer available'),
  );
  await waitFor(() => expect(options).toHaveBeenCalledTimes(2));
});
