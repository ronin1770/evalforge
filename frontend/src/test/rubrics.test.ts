import { describe, expect, it } from 'vitest';
import {
  canManageRubrics,
  createDraftFromPublished,
  fixtures,
  parseStore,
  previewTotal,
  publishDraft,
  saveDraft,
  storageKey,
  validation,
  type RubricVersion,
} from '../lib/rubrics';
import { storageKey as evaluationKey, assignment } from '../lib/evaluation';
const base = fixtures('tenant-a');
const published = base.versions[0];
describe('rubric rules', () => {
  it('limits management to Owner and Admin', () =>
    expect(
      ['owner', 'admin', 'evaluator', 'viewer'].map(canManageRubrics),
    ).toEqual([true, true, false, false]));
  it('validates weights, names and scales', () => {
    expect(validation(published)).toEqual({});
    for (const weight of [0, -1, NaN, 1.5, 101])
      expect(
        validation({
          ...published,
          criteria: [
            { ...published.criteria[0], weight },
            ...published.criteria.slice(1),
          ],
        })['criterion-0-weight'],
      ).toBeTruthy();
    for (const weight of [39, 41])
      expect(
        validation({
          ...published,
          criteria: published.criteria.map((c, i) =>
            i === 0 ? { ...c, weight } : c,
          ),
        }).total,
      ).toBeTruthy();
    expect(
      validation({
        ...published,
        criteria: published.criteria.map((c, i) =>
          i === 0 ? { ...c, name: ' ' } : c,
        ),
      })['criterion-0-name'],
    ).toBeTruthy();
    expect(
      validation({
        ...published,
        criteria: published.criteria.map((c, i) =>
          i === 1 ? { ...c, name: ' accuracy ' } : c,
        ),
      })['criterion-1-name'],
    ).toBeTruthy();
    expect(
      validation({
        ...published,
        criteria: [
          {
            ...published.criteria[0],
            scale: { type: 'numeric', min: 1.5, max: 5 },
          },
          ...published.criteria.slice(1),
        ],
      })['criterion-0-scale'],
    ).toBeTruthy();
    const labeled: RubricVersion = {
      ...published,
      criteria: [
        {
          ...published.criteria[0],
          scale: {
            type: 'labeled',
            options: [
              { id: 'a', label: 'Poor', value: 1 },
              { id: 'b', label: 'poor', value: 1 },
            ],
          },
        },
        ...published.criteria.slice(1),
      ],
    };
    expect(validation(labeled)['criterion-0-scale']).toBeTruthy();
  });
  it('normalizes mixed scales and leaves incomplete previews unset', () => {
    const mixed = base.versions.find(
      (v) => v.rubricId === 'tenant-a-helpful' && v.status === 'published',
    )!;
    expect(previewTotal(mixed, { helpfulness: 5, tone: 0 })).toBe(60);
    expect(previewTotal(mixed, { helpfulness: 1, tone: 10 })).toBe(40);
    expect(previewTotal(mixed, { helpfulness: 5 })).toBeNull();
    expect(previewTotal(mixed, { helpfulness: 6, tone: 10 })).toBeNull();
  });
  it('forks only one draft and preserves published snapshots', () => {
    const [forked, draft] = createDraftFromPublished(base, 'tenant-a-support');
    expect(draft.version).toBe(2);
    expect(createDraftFromPublished(forked, 'tenant-a-support')[0]).toEqual(
      forked,
    );
    const edited = { ...draft, name: 'Updated' };
    const next = publishDraft(saveDraft(forked, edited), draft.id);
    expect(next.versions.find((v) => v.id === published.id)).toEqual(published);
    expect(next.versions.find((v) => v.id === draft.id)?.status).toBe(
      'published',
    );
    expect(() => saveDraft(next, edited)).toThrow();
  });
  it('isolates tenant keys, rejects corruption, and preserves P3-04 keys', () => {
    expect(storageKey('a')).not.toBe(storageKey('b'));
    expect(parseStore(JSON.stringify(base), 'tenant-b')).toBeNull();
    expect(parseStore('{oops', 'tenant-a')).toBeNull();
    expect(
      parseStore(JSON.stringify({ ...base, schema: 2 }), 'tenant-a'),
    ).toBeNull();
    expect(parseStore(JSON.stringify(base), 'tenant-a')).toEqual(base);
    expect(evaluationKey(assignment, 'item-1')).toContain('evaluation');
    expect(storageKey('demo-tenant')).not.toBe(
      evaluationKey(assignment, 'item-1'),
    );
  });
});
