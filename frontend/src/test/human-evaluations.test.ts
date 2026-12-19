import { beforeEach, describe, expect, it } from 'vitest';
import { initialize, key } from '@/lib/assignments';
import { assignment, storageKey } from '@/lib/evaluation';
import {
  metrics,
  submissionDetail,
  visibleSubmissions,
  visibleTasks,
} from '@/lib/human-evaluations';

beforeEach(() => localStorage.clear());
describe('human evaluations', () => {
  it('retrieves a newly persisted response submission', () => {
    initialize('tenant-a', 'verified-user');
    const evaluation = {
      ...assignment,
      tenantId: 'tenant-a',
      evaluatorId: 'verified-user',
    };
    localStorage.setItem(
      storageKey(evaluation, 'item-2'),
      JSON.stringify({
        itemId: 'item-2',
        scores: { accuracy: 4, safe: 'pass' },
        feedback: 'Reviewed',
        status: 'submitted',
        updatedAt: '2026-12-02T10:00:00.000Z',
        submittedAt: '2026-12-02T10:00:00.000Z',
        reviewerId: 'verified-user',
        rubricVersionId: 'tenant-a-support-v1',
      }),
    );
    const detail = submissionDetail(
      'tenant-a',
      'verified-user',
      'evaluator',
      'seed-assignment',
      'item-2',
    );
    expect(detail?.draft.feedback).toBe('Reviewed');
    expect(detail?.draft.scores.accuracy).toBe(4);
    expect(detail?.rubricVersion).toBe(1);
  });
  it('counts response tasks and separates completed tasks without submission details', () => {
    initialize('tenant-a', 'verified-user');
    const tasks = visibleTasks('tenant-a', 'verified-user', 'owner');
    const m = metrics(tasks);
    expect(m.assigned).toBe(tasks.length);
    expect(m.submitted).toBe(1);
    expect(m.unavailable).toBe(1);
    expect(m.pending + m.inProgress + m.submitted + m.unavailable).toBe(
      m.assigned,
    );
  });
  it('scopes evaluator records and resolves the actual reviewer for managers and viewers', () => {
    initialize('tenant-a', 'verified-user');
    expect(visibleSubmissions('tenant-a', 'other', 'evaluator')).toHaveLength(
      0,
    );
    expect(
      submissionDetail(
        'tenant-a',
        'other',
        'owner',
        'seed-assignment',
        'item-1',
      )?.entry.reviewerId,
    ).toBe('verified-user');
    expect(
      submissionDetail(
        'tenant-a',
        'other',
        'viewer',
        'seed-assignment',
        'item-1',
      )?.draft.reviewerId,
    ).toBe('verified-user');
    expect(
      submissionDetail(
        'tenant-b',
        'other',
        'admin',
        'seed-assignment',
        'item-1',
      )?.assignment.tenantId,
    ).toBe('tenant-b');
  });
  it('rejects malformed or incomplete saved submissions', () => {
    initialize('tenant-a', 'verified-user');
    const evaluation = {
      ...assignment,
      tenantId: 'tenant-a',
      evaluatorId: 'verified-user',
    };
    const storage = storageKey(evaluation, 'item-1');
    const valid = JSON.parse(localStorage.getItem(storage)!);
    expect(valid.rubricVersionId).toBe('tenant-a-support-v1');
    localStorage.setItem(storage, '{bad');
    expect(
      visibleSubmissions('tenant-a', 'verified-user', 'owner'),
    ).toHaveLength(0);
    localStorage.setItem(
      storage,
      JSON.stringify({ ...valid, reviewerId: 'other' }),
    );
    expect(
      visibleSubmissions('tenant-a', 'verified-user', 'owner'),
    ).toHaveLength(0);
    localStorage.setItem(key('tenant-a'), '{bad');
    expect(() => visibleTasks('tenant-a', 'verified-user', 'owner')).toThrow();
  });
});
