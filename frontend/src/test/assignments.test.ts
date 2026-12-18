import { beforeEach, describe, expect, it } from 'vitest';
import {
  canSubmit,
  create,
  key,
  list,
  queue,
  reassign,
  status,
} from '@/lib/assignments';

beforeEach(() => localStorage.clear());
describe('assignment repository', () => {
  it('seeds tenant-scoped statuses and rejects invalid or duplicate responses', () => {
    expect(list('tenant-a').map(status)).toEqual([
      'in_progress',
      'pending',
      'completed',
    ]);
    expect(list('tenant-b')[0].tenantId).toBe('tenant-b');
    expect(() =>
      create('tenant-a', 'admin', 'demo-run-01', ['item-1'], 'reviewer-2'),
    ).toThrow(/already assigned/);
    expect(() =>
      create('tenant-a', 'admin', 'demo-run-01', ['item-3'], 'reviewer-2'),
    ).toThrow(/ineligible/);
    expect(() =>
      create(
        'tenant-a',
        'admin',
        'demo-run-01',
        ['item-1', 'item-1'],
        'reviewer-2',
      ),
    ).toThrow(/unique/);
    expect(() =>
      create(
        'tenant-a',
        'admin',
        'demo-run-01',
        ['item-2'],
        'inactive-reviewer',
      ),
    ).toThrow(/active reviewer/);
    expect(() =>
      create(
        'tenant-a',
        'admin',
        'tenant-b-run-02',
        ['tenant-b-response-1'],
        'reviewer-2',
      ),
    ).toThrow(/valid run/);
  });
  it('moves only outstanding work and rejects stale ownership', () => {
    const before = list('tenant-a')[0];
    const after = reassign(
      'tenant-a',
      before.id,
      'admin',
      'reviewer-2',
      before.updatedAt,
    );
    expect(after.entries[0].reviewerId).toBe('demo-evaluator');
    expect(after.entries[0].status).toBe('completed');
    expect(after.entries[1].reviewerId).toBe('reviewer-2');
    expect(
      queue('tenant-a', 'demo-evaluator').some(
        (x) => x.entry.responseId === 'item-2',
      ),
    ).toBe(false);
    expect(
      queue('tenant-a', 'reviewer-2').some(
        (x) => x.entry.responseId === 'item-2',
      ),
    ).toBe(true);
    expect(canSubmit('tenant-a', 'item-2', 'demo-evaluator')).toBe(false);
    expect(canSubmit('tenant-a', 'item-2', 'reviewer-2')).toBe(true);
    expect(() =>
      reassign(
        'tenant-a',
        before.id,
        'admin',
        'admin-reviewer',
        before.updatedAt,
      ),
    ).toThrow(/changed/);
  });
  it('recovers from empty storage and reports corrupt storage', () => {
    expect(list('tenant-a')).toHaveLength(3);
    localStorage.setItem(key('tenant-a'), '{');
    expect(() => list('tenant-a')).toThrow(/corrupt/);
  });
  it('creates and persists an eligible assignment', () => {
    const a = create(
      'tenant-a',
      'admin',
      'tenant-a-run-02',
      ['tenant-a-response-4'],
      'reviewer-2',
    );
    expect(a.entries[0].status).toBe('pending');
    expect(list('tenant-a').some((x) => x.id === a.id)).toBe(true);
    expect(() =>
      create(
        'tenant-a',
        'admin',
        'tenant-a-run-02',
        ['tenant-a-response-4'],
        'reviewer-2',
      ),
    ).toThrow(/already assigned/);
  });
});
