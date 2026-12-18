import { describe, expect, it } from 'vitest';
import { destinationsFor } from '../lib/navigation';
import { normalizeError } from '../lib/api';
import { tenantContext, tenantKey } from '../lib/tenant';
const memberships = {
  items: [
    {
      tenant_id: 'a',
      tenant_name: 'Acme',
      role: 'evaluator' as const,
      status: 'active' as const,
    },
  ],
};
describe('tenant foundation', () => {
  it('fails closed without verified membership', () => {
    expect(tenantContext('user', memberships, 'other')).toBeNull();
    expect(tenantContext('', memberships, 'a')).toBeNull();
  });
  it('scopes keys by identity and tenant', () => {
    const a = tenantContext('user', memberships, 'a')!;
    expect(tenantKey(a, 'runs')).toEqual([
      'user',
      'user',
      'tenant',
      'a',
      'runs',
    ]);
    expect(tenantKey(a, 'runs')).not.toEqual([
      'user',
      'other',
      'tenant',
      'a',
      'runs',
    ]);
  });
  it('hides manager navigation from evaluators', () => {
    const labels = destinationsFor('evaluator').map((i) => i.label);
    expect(labels).toContain('My Evaluation Queue');
    expect(labels).not.toContain('Assignments');
    expect(destinationsFor('viewer').map((i) => i.label)).not.toContain(
      'My Evaluation Queue',
    );
  });
  it('normalizes API status safely', () => {
    expect(normalizeError(401).kind).toBe('unauthorized');
    expect(normalizeError(429).kind).toBe('rate_limited');
    expect(normalizeError(503).kind).toBe('server');
  });
});
