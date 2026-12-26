import { expect, it, vi } from 'vitest';
import CreateEvaluation from '../app/t/[tenantId]/evaluations/new/page';
import MyQueue from '../app/t/[tenantId]/my-queue/page';
import TenantHome from '../app/t/[tenantId]/page';
import { getSession } from '../lib/session';

vi.mock('../lib/session', () => ({ getSession: vi.fn() }));
vi.mock('next/navigation', () => ({
  forbidden: () => {
    throw new Error('FORBIDDEN');
  },
  redirect: (url: string) => {
    throw new Error(`REDIRECT:${url}`);
  },
}));
vi.mock('../components/server-queue-app', () => ({
  ServerQueueApp: () => null,
}));

const session = vi.mocked(getSession);
const params = { params: Promise.resolve({ tenantId: 'tenant-a' }) };
function asRole(role: 'owner' | 'admin' | 'evaluator' | 'viewer') {
  session.mockResolvedValue({
    status: 'authenticated',
    userId: 'user',
    memberships: {
      items: [
        { tenant_id: 'tenant-a', tenant_name: 'A', role, status: 'active' },
      ],
    },
  });
}

it('lands each role in its intended workspace', async () => {
  for (const role of ['owner', 'admin', 'viewer'] as const) {
    asRole(role);
    await expect(TenantHome(params)).rejects.toThrow(
      'REDIRECT:/t/tenant-a/dashboard',
    );
  }
  asRole('evaluator');
  await expect(TenantHome(params)).rejects.toThrow(
    'REDIRECT:/t/tenant-a/my-queue',
  );
});

it('protects the wizard entry and evaluator queue by permission', async () => {
  for (const role of ['owner', 'admin'] as const) {
    asRole(role);
    expect((await CreateEvaluation(params)).props.children).toContain(
      'not yet available',
    );
  }
  for (const role of ['evaluator', 'viewer'] as const) {
    asRole(role);
    await expect(CreateEvaluation(params)).rejects.toThrow('FORBIDDEN');
  }
  asRole('evaluator');
  expect((await MyQueue(params)).props.tenantId).toBe('tenant-a');
  asRole('viewer');
  await expect(MyQueue(params)).rejects.toThrow('FORBIDDEN');
});
