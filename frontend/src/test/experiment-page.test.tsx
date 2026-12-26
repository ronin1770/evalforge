import { expect, it, vi } from 'vitest';
import ExperimentsPage from '../app/t/[tenantId]/experiments/[[...parts]]/page';
import { getSession } from '../lib/session';

vi.mock('../lib/session', () => ({ getSession: vi.fn() }));
vi.mock('next/navigation', () => ({
  forbidden: () => {
    throw new Error('FORBIDDEN');
  },
}));
vi.mock('../components/experiment-app', () => ({ ExperimentApp: () => null }));
const session = vi.mocked(getSession);
const params = { params: Promise.resolve({ tenantId: 'tenant', parts: [] }) };

it('denies evaluators and allows roles with result identity access', async () => {
  for (const role of ['evaluator', 'viewer', 'owner', 'admin'] as const) {
    session.mockResolvedValue({
      status: 'authenticated',
      userId: 'user',
      memberships: {
        items: [
          {
            tenant_id: 'tenant',
            tenant_name: 'Tenant',
            role,
            status: 'active',
          },
        ],
      },
    });
    if (role === 'evaluator')
      await expect(ExperimentsPage(params)).rejects.toThrow('FORBIDDEN');
    else expect((await ExperimentsPage(params)).props.tenantId).toBe('tenant');
  }
});

it('accepts an experiment run detail route', async () => {
  session.mockResolvedValue({
    status: 'authenticated',
    userId: 'user',
    memberships: {
      items: [
        {
          tenant_id: 'tenant',
          tenant_name: 'Tenant',
          role: 'owner',
          status: 'active',
        },
      ],
    },
  });
  const id = '11111111-1111-1111-1111-111111111111';
  const run = '22222222-2222-2222-2222-222222222222';
  const page = await ExperimentsPage({
    params: Promise.resolve({ tenantId: 'tenant', parts: [id, 'runs', run] }),
  });
  expect(page.props.parts).toEqual([id, 'runs', run]);
});
