import { describe, expect, it } from 'vitest';
import { clearTenantData, createQueryClient } from '../lib/query';
import { tenantKey, type VerifiedContext } from '../lib/tenant';
const context: VerifiedContext = {
  userId: 'u',
  membership: {
    tenant_id: 'a',
    tenant_name: 'A',
    role: 'viewer',
    status: 'active',
  },
};
describe('tenant switch', () => {
  it('removes prior tenant data while preserving other tenants', async () => {
    const client = createQueryClient();
    client.setQueryData(tenantKey(context, 'runs'), 'A data');
    client.setQueryData(['user', 'u', 'tenant', 'b', 'runs'], 'B data');
    await clearTenantData(client, context);
    expect(client.getQueryData(tenantKey(context, 'runs'))).toBeUndefined();
    expect(client.getQueryData(['user', 'u', 'tenant', 'b', 'runs'])).toBe(
      'B data',
    );
  });
});
