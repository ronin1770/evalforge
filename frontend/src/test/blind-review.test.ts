import { beforeEach, describe, expect, it } from 'vitest';
import {
  blindResponse,
  presentationOrder,
  responseLabel,
} from '@/lib/blind-review';
import { assignment as evaluation } from '@/lib/evaluation';
import { key, list, type Assignment } from '@/lib/assignments';

beforeEach(() => localStorage.clear());
describe('blind review presentation', () => {
  it('removes model identity and metadata from evaluator response data', () => {
    const result = blindResponse(evaluation.items[0], 'Response A');
    expect(result.label).toBe('Response A');
    expect(JSON.stringify(result)).not.toMatch(
      /Demo provider|demo-model|latencyMs|modelId|provider/,
    );
  });
  it('persists legacy entry order and labels across reloads', () => {
    const state = {
      version: 1,
      revision: 0,
      assignments: [
        {
          id: 'legacy',
          tenantId: 'tenant-a',
          runId: 'demo-run-01',
          reviewerId: 'demo-evaluator',
          createdAt: '2026-01-01',
          updatedAt: '2026-01-01',
          events: [],
          entries: ['item-2', 'item-1'].map((responseId) => ({
            responseId,
            reviewerId: 'demo-evaluator',
            status: 'pending',
          })),
        },
      ],
    };
    localStorage.setItem(key('tenant-a'), JSON.stringify(state));
    const first = list('tenant-a')[0];
    expect(presentationOrder(first)).toEqual(['item-2', 'item-1']);
    expect(responseLabel(first, 'item-2')).toBe('Response A');
    expect(list('tenant-a')[0].presentationOrder).toEqual(['item-2', 'item-1']);
    expect(
      JSON.parse(localStorage.getItem(key('tenant-a'))!).assignments[0]
        .presentationOrder,
    ).toEqual(['item-2', 'item-1']);
  });
  it('rejects corrupt presentation order rather than reshuffling', () => {
    const assignment = {
      ...list('tenant-a')[0],
      presentationOrder: ['missing'],
    } as Assignment;
    expect(() => presentationOrder(assignment)).toThrow(/invalid/);
  });
});
