import { beforeEach, describe, expect, it } from 'vitest';
import { initialize, queue, reassign, task } from '@/lib/assignments';
import { queueTasks, selectTasks } from '@/lib/queue';
import { assignment as evaluation, storageKey } from '@/lib/evaluation';

beforeEach(() => localStorage.clear());
describe('personal queue', () => {
  it('binds fixtures to the verified user and isolates tenant and reviewer', () => {
    initialize('tenant-a', 'verified-user');
    expect(queue('tenant-a', 'verified-user').length).toBeGreaterThan(10);
    expect(queue('tenant-a', 'demo-evaluator')).toHaveLength(0);
    expect(queue('tenant-b', 'verified-user')).toHaveLength(0);
    expect(
      localStorage.getItem(
        storageKey(
          { ...evaluation, tenantId: 'tenant-a', evaluatorId: 'verified-user' },
          'item-2',
        ),
      ),
    ).toContain('Check the invitation');
    expect(
      localStorage.getItem(
        storageKey(
          { ...evaluation, tenantId: 'tenant-b', evaluatorId: 'verified-user' },
          'item-2',
        ),
      ),
    ).toBeNull();
  });
  it('filters, sorts, paginates, and resolves composite identity', () => {
    initialize('tenant-a', 'verified-user');
    const items = queueTasks('tenant-a', 'verified-user');
    expect(items.find((i) => i.entry.responseId === 'item-2')?.draftState).toBe(
      'valid',
    );
    expect(selectTasks(items, '', 'all', 1).rows).toHaveLength(10);
    expect(selectTasks(items, '', 'all', 2).rows.length).toBeGreaterThan(0);
    expect(
      selectTasks(items, 'support response', 'pending', 1).total,
    ).toBeGreaterThan(0);
    expect(
      task('tenant-a', 'verified-user', 'seed-assignment', 'item-2'),
    ).toBeTruthy();
    expect(
      task('tenant-a', 'verified-user', 'wrong', 'item-2'),
    ).toBeUndefined();
  });
  it('invalidates the former reviewer after reassignment and keeps drafts private', () => {
    initialize('tenant-a', 'verified-user');
    const a = queue('tenant-a', 'verified-user').find(
      (i) => i.entry.responseId === 'item-2',
    )!.assignment;
    reassign('tenant-a', a.id, 'admin', 'reviewer-2', a.updatedAt);
    expect(task('tenant-a', 'verified-user', a.id, 'item-2')).toBeUndefined();
    expect(task('tenant-a', 'reviewer-2', a.id, 'item-2')).toBeTruthy();
    expect(
      queueTasks('tenant-a', 'reviewer-2').find(
        (i) => i.entry.responseId === 'item-2',
      )?.draftState,
    ).toBe('none');
  });
});
