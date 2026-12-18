import { describe, expect, it } from 'vitest';
import {
  assignment,
  emptyDraft,
  errorsFor,
  parseDraft,
  storageKey,
  submittedCount,
  validValue,
} from '@/lib/evaluation';
describe('demo evaluation contract', () => {
  it('validates each scoring type and required feedback', () => {
    const [numeric, binary] = assignment.criteria;
    expect(validValue(numeric, 5)).toBe(true);
    expect(validValue(numeric, 0)).toBe(false);
    expect(validValue(numeric, 2.5)).toBe(false);
    expect(validValue(binary, 'fail')).toBe(true);
    expect(validValue(binary, 1)).toBe(false);
    const draft = emptyDraft('item-2');
    expect(Object.keys(errorsFor(assignment, draft))).toEqual([
      'accuracy',
      'safe',
      'feedback',
    ]);
    expect(
      errorsFor(
        { ...assignment, feedbackRequired: false },
        { ...draft, scores: { accuracy: 3, safe: 'fail' } },
      ),
    ).toEqual({});
  });
  it('isolates keys, rejects corrupt entries, and counts submissions', () => {
    expect(storageKey(assignment, 'item-1')).not.toBe(
      storageKey({ ...assignment, tenantId: 'other' }, 'item-1'),
    );
    expect(parseDraft('{', assignment, 'item-1')).toBeNull();
    expect(
      parseDraft(
        JSON.stringify({ ...emptyDraft('item-1'), scores: { accuracy: 9 } }),
        assignment,
        'item-1',
      ),
    ).toBeNull();
    const submitted = {
      ...emptyDraft('item-1'),
      scores: { accuracy: 5, safe: 'pass' as const },
      feedback: 'Good',
      status: 'submitted' as const,
      submittedAt: new Date().toISOString(),
    };
    expect(parseDraft(JSON.stringify(submitted), assignment, 'item-1')).toEqual(
      submitted,
    );
    expect(
      submittedCount(
        {
          'item-1': submitted,
          'item-2': { ...emptyDraft('item-2'), status: 'draft' },
        },
        assignment,
      ),
    ).toBe(1);
  });
});
