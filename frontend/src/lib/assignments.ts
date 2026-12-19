import {
  assignment as evaluation,
  demoSeed,
  parseDraft,
  storageKey,
} from './evaluation';
import { presentationOrder } from './blind-review';

export type Status = 'pending' | 'in_progress' | 'completed';
export type Reviewer = {
  id: string;
  name: string;
  tenantId: string;
  role: 'admin' | 'evaluator';
  active: boolean;
};
export type Response = {
  id: string;
  runId: string;
  model: string;
  preview: string;
  eligible: boolean;
};
export type Run = {
  id: string;
  name: string;
  datasetName: string;
  rubricVersionId: string;
  responses: Response[];
};
export type Entry = {
  responseId: string;
  reviewerId: string;
  status: Status;
  completedAt?: string;
};
export type Event = {
  id: string;
  type: 'created' | 'reassigned';
  actorId: string;
  fromReviewerId?: string;
  toReviewerId: string;
  responseIds: string[];
  timestamp: string;
};
export type Assignment = {
  id: string;
  presentationOrder?: string[];
  tenantId: string;
  runId: string;
  reviewerId: string;
  entries: Entry[];
  events: Event[];
  createdAt: string;
  updatedAt: string;
};
type State = { version: 1; revision: number; assignments: Assignment[] };
const stamp = '2026-12-01T10:00:00.000Z';
export const reviewers = (tenantId: string): Reviewer[] => [
  {
    id: 'demo-evaluator',
    name: 'Demo Evaluator',
    tenantId,
    role: 'evaluator',
    active: true,
  },
  {
    id: 'reviewer-2',
    name: 'Reviewer Two',
    tenantId,
    role: 'evaluator',
    active: true,
  },
  {
    id: 'admin-reviewer',
    name: 'Admin Reviewer',
    tenantId,
    role: 'admin',
    active: true,
  },
  {
    id: 'inactive-reviewer',
    name: 'Inactive Reviewer',
    tenantId,
    role: 'evaluator',
    active: false,
  },
];
export const runs = (tenantId: string): Run[] => [
  {
    id: evaluation.runId,
    name: 'Answer quality',
    datasetName: evaluation.datasetName,
    rubricVersionId: `${tenantId}-support-v1`,
    responses: evaluation.items.map((item) => ({
      id: item.id,
      runId: evaluation.runId,
      model: item.modelId ?? '',
      preview: item.prompt,
      eligible: item.responseStatus === 'completed',
    })),
  },
  {
    id: `${tenantId}-run-02`,
    name: 'Response comparison',
    datasetName: 'Response comparison dataset',
    rubricVersionId: `${tenantId}-support-v1`,
    responses: [
      {
        id: `${tenantId}-response-1`,
        runId: `${tenantId}-run-02`,
        model: 'model-b',
        preview: 'Summarize a support request.',
        eligible: true,
      },
      {
        id: `${tenantId}-response-2`,
        runId: `${tenantId}-run-02`,
        model: 'model-c',
        preview: 'Draft a reply.',
        eligible: true,
      },
      {
        id: `${tenantId}-response-3`,
        runId: `${tenantId}-run-02`,
        model: 'model-c',
        preview: 'Failed response.',
        eligible: false,
      },
      {
        id: `${tenantId}-response-4`,
        runId: `${tenantId}-run-02`,
        model: 'model-b',
        preview: 'Explain account recovery.',
        eligible: true,
      },
    ],
  },
  {
    id: `${tenantId}-run-03`,
    name: 'Support response review',
    datasetName: 'Support review dataset',
    rubricVersionId: `${tenantId}-support-v1`,
    responses: Array.from({ length: 12 }, (_, i) => ({
      id: `${tenantId}-review-${String(i + 1).padStart(2, '0')}`,
      runId: `${tenantId}-run-03`,
      model: 'demo-model',
      preview: `Review support response ${i + 1}.`,
      eligible: true,
    })),
  },
];
const seed = (tenantId: string, currentUserId = 'demo-evaluator'): State => ({
  version: 1,
  revision: 0,
  assignments: [
    {
      id: 'seed-assignment',
      tenantId,
      runId: evaluation.runId,
      reviewerId: currentUserId,
      createdAt: stamp,
      updatedAt: stamp,
      entries: [
        {
          responseId: 'item-1',
          reviewerId: currentUserId,
          status: 'completed',
          completedAt: stamp,
        },
        {
          responseId: 'item-2',
          reviewerId: currentUserId,
          status: 'in_progress',
        },
      ],
      events: [
        {
          id: 'seed-event',
          type: 'created',
          actorId: 'demo-admin',
          toReviewerId: currentUserId,
          responseIds: ['item-1', 'item-2'],
          timestamp: stamp,
        },
      ],
    },
    {
      id: 'seed-pending',
      tenantId,
      runId: `${tenantId}-run-02`,
      reviewerId: 'reviewer-2',
      createdAt: stamp,
      updatedAt: stamp,
      entries: [
        {
          responseId: `${tenantId}-response-1`,
          reviewerId: 'reviewer-2',
          status: 'pending',
        },
      ],
      events: [
        {
          id: 'seed-pending-event',
          type: 'created',
          actorId: 'demo-admin',
          toReviewerId: 'reviewer-2',
          responseIds: [`${tenantId}-response-1`],
          timestamp: stamp,
        },
      ],
    },
    {
      id: 'seed-completed',
      tenantId,
      runId: `${tenantId}-run-02`,
      reviewerId: 'reviewer-2',
      createdAt: stamp,
      updatedAt: stamp,
      entries: [
        {
          responseId: `${tenantId}-response-2`,
          reviewerId: 'admin-reviewer',
          status: 'completed',
          completedAt: stamp,
        },
      ],
      events: [
        {
          id: 'seed-completed-created',
          type: 'created',
          actorId: 'demo-admin',
          toReviewerId: 'reviewer-2',
          responseIds: [`${tenantId}-response-2`],
          timestamp: stamp,
        },
        {
          id: 'seed-completed-moved',
          type: 'reassigned',
          actorId: 'demo-admin',
          fromReviewerId: 'reviewer-2',
          toReviewerId: 'admin-reviewer',
          responseIds: [`${tenantId}-response-2`],
          timestamp: stamp,
        },
      ],
    },
  ],
});
export const key = (tenantId: string) =>
  `evalforge:assignments:v1:${encodeURIComponent(tenantId)}`;
export function initialize(tenantId: string, verifiedUserId: string) {
  if (!verifiedUserId) return;
  if (localStorage.getItem(key(tenantId)) !== null) return;
  const state = seed(tenantId, verifiedUserId);
  const runId = `${tenantId}-run-03`;
  state.assignments.push(
    ...Array.from({ length: 12 }, (_, i): Assignment => {
      const responseId = `${tenantId}-review-${String(i + 1).padStart(2, '0')}`;
      const reviewerId = i < 11 ? verifiedUserId : 'reviewer-2';
      return {
        id: `${tenantId}-seed-${i + 1}`,
        tenantId,
        runId,
        reviewerId,
        createdAt: stamp,
        updatedAt: stamp,
        entries: [
          {
            responseId,
            reviewerId,
            status: i === 0 ? 'in_progress' : 'pending',
          },
        ],
        events: [
          {
            id: `${tenantId}-event-${i + 1}`,
            type: 'created',
            actorId: 'demo-admin',
            toReviewerId: reviewerId,
            responseIds: [responseId],
            timestamp: stamp,
          },
        ],
      };
    }),
  );
  const draftAssignment = {
    ...evaluation,
    tenantId,
    evaluatorId: verifiedUserId,
  };
  for (const itemId of ['item-1', 'item-2'])
    localStorage.setItem(
      storageKey(draftAssignment, itemId),
      JSON.stringify(
        itemId === 'item-1'
          ? {
              ...demoSeed[itemId],
              reviewerId: verifiedUserId,
              rubricVersionId: `${tenantId}-support-v1`,
            }
          : demoSeed[itemId],
      ),
    );
  write(tenantId, normalizeState(state, tenantId));
}
export class RepositoryError extends Error {}
export function status(a: Assignment): Status {
  if (a.entries.every((e) => e.status === 'completed')) return 'completed';
  if (a.entries.every((e) => e.status === 'pending')) return 'pending';
  return 'in_progress';
}
export const completed = (a: Assignment) =>
  a.entries.filter((e) => e.status === 'completed').length;
export function read(tenantId: string): State {
  let raw: string | null;
  try {
    raw = localStorage.getItem(key(tenantId));
  } catch {
    throw new RepositoryError(
      'Browser storage is unavailable. Enable storage and retry.',
    );
  }
  if (!raw) return normalizeState(seed(tenantId), tenantId);
  try {
    const state = JSON.parse(raw) as State;
    if (
      state.version !== 1 ||
      !Array.isArray(state.assignments) ||
      !Number.isInteger(state.revision) ||
      state.assignments.some(
        (a) => a.tenantId !== tenantId || !Array.isArray(a.entries),
      )
    )
      throw new Error();
    return normalizeState(state, tenantId);
  } catch {
    throw new RepositoryError(
      'Saved assignment data is corrupt. Clear this tenant’s demo data to recover.',
    );
  }
}
function normalizeState(state: State, tenantId: string): State {
  let changed = false;
  const assignments = state.assignments.map((a) => {
    if (a.presentationOrder) {
      presentationOrder(a);
      return a;
    }
    changed = true;
    return {
      ...a,
      presentationOrder: a.entries.map((entry) => entry.responseId),
    };
  });
  if (!changed) return state;
  const normalized = { ...state, assignments };
  try {
    localStorage.setItem(key(tenantId), JSON.stringify(normalized));
  } catch {
    /* read-only storage */
  }
  return normalized;
}
function write(tenantId: string, state: State) {
  try {
    localStorage.setItem(key(tenantId), JSON.stringify(state));
  } catch {
    throw new RepositoryError(
      'Browser storage is unavailable. Assignment was not saved.',
    );
  }
  window.dispatchEvent(new globalThis.Event('evalforge-assignments-change'));
}
export const list = (tenantId: string) =>
  read(tenantId).assignments.map((a) => ({
    ...a,
    entries: a.entries.map((e) => ({
      ...e,
      status: currentStatus(tenantId, a, e),
    })),
  }));
export const get = (tenantId: string, id: string) =>
  list(tenantId).find((a) => a.id === id);
export function currentStatus(
  tenantId: string,
  a: Assignment,
  e: Entry,
): Status {
  if (e.status === 'completed') return 'completed';
  const run = runs(tenantId).find((r) => r.id === a.runId);
  if (!run?.responses.some((r) => r.id === e.responseId)) return e.status;
  const draftAssignment = {
    ...evaluation,
    tenantId,
    evaluatorId: e.reviewerId,
    id: a.runId === evaluation.runId ? evaluation.id : a.runId,
  };
  let raw: string | null = null;
  try {
    raw = localStorage.getItem(storageKey(draftAssignment, e.responseId));
  } catch {
    /* repository handles persistence errors separately */
  }
  const draft =
    parseDraft(raw, draftAssignment, e.responseId) ??
    (e.reviewerId === 'demo-evaluator' ? demoSeed[e.responseId] : undefined);
  return draft?.status === 'submitted'
    ? 'completed'
    : draft?.status === 'draft'
      ? 'in_progress'
      : e.status;
}
export const queue = (tenantId: string, reviewerId: string) =>
  list(tenantId).flatMap((a) =>
    a.entries
      .filter((e) => e.reviewerId === reviewerId)
      .map((e) => ({
        assignment: a,
        entry: e,
        status: currentStatus(tenantId, a, e),
      })),
  );
export const task = (
  tenantId: string,
  reviewerId: string,
  assignmentId: string,
  responseId: string,
) =>
  queue(tenantId, reviewerId).find(
    ({ assignment, entry }) =>
      assignment.id === assignmentId && entry.responseId === responseId,
  );
export function create(
  tenantId: string,
  actorId: string,
  runId: string,
  responseIds: string[],
  reviewerId: string,
): Assignment {
  const state = read(tenantId);
  const run = runs(tenantId).find((r) => r.id === runId);
  if (!run) throw new RepositoryError('Select a valid run in this tenant.');
  if (!responseIds.length || new Set(responseIds).size !== responseIds.length)
    throw new RepositoryError('Select at least one unique response.');
  if (!reviewers(tenantId).some((r) => r.id === reviewerId && r.active))
    throw new RepositoryError('Select an active reviewer in this tenant.');
  if (
    responseIds.some(
      (id) => !run.responses.some((r) => r.id === id && r.eligible),
    )
  )
    throw new RepositoryError(
      'Selection contains an ineligible or stale response.',
    );
  if (
    state.assignments.some((a) =>
      a.entries.some((e) => responseIds.includes(e.responseId)),
    )
  )
    throw new RepositoryError(
      'A selected response is already assigned. Refresh and choose another.',
    );
  const now = new Date().toISOString();
  const id = `assignment-${crypto.randomUUID()}`;
  const assignment: Assignment = {
    id,
    presentationOrder: [...responseIds],
    tenantId,
    runId,
    reviewerId,
    createdAt: now,
    updatedAt: now,
    entries: responseIds.map((responseId) => ({
      responseId,
      reviewerId,
      status: 'pending',
    })),
    events: [
      {
        id: crypto.randomUUID(),
        type: 'created',
        actorId,
        toReviewerId: reviewerId,
        responseIds,
        timestamp: now,
      },
    ],
  };
  write(tenantId, {
    ...state,
    revision: state.revision + 1,
    assignments: [...state.assignments, assignment],
  });
  return assignment;
}
export function reassign(
  tenantId: string,
  id: string,
  actorId: string,
  targetId: string,
  expectedUpdatedAt: string,
): Assignment {
  const state = read(tenantId);
  const a = state.assignments.find((x) => x.id === id);
  if (!a || a.updatedAt !== expectedUpdatedAt)
    throw new RepositoryError('Assignment changed. Refresh and try again.');
  if (!reviewers(tenantId).some((r) => r.id === targetId && r.active))
    throw new RepositoryError('Select an active reviewer in this tenant.');
  const outstanding = a.entries.filter(
    (e) => currentStatus(tenantId, a, e) !== 'completed',
  );
  if (!outstanding.length)
    throw new RepositoryError('All responses are completed.');
  const owners = [...new Set(outstanding.map((e) => e.reviewerId))];
  if (owners.length !== 1 || owners[0] === targetId)
    throw new RepositoryError(
      'Choose a different reviewer for outstanding work.',
    );
  const now = new Date().toISOString();
  const next: Assignment = {
    ...a,
    updatedAt: now,
    entries: a.entries.map((e) =>
      outstanding.includes(e)
        ? { ...e, reviewerId: targetId, status: 'pending' }
        : e,
    ),
    events: [
      ...a.events,
      {
        id: crypto.randomUUID(),
        type: 'reassigned',
        actorId,
        fromReviewerId: owners[0],
        toReviewerId: targetId,
        responseIds: outstanding.map((e) => e.responseId),
        timestamp: now,
      },
    ],
  };
  write(tenantId, {
    ...state,
    revision: state.revision + 1,
    assignments: state.assignments.map((x) => (x.id === id ? next : x)),
  });
  return next;
}
export function canSubmit(
  tenantId: string,
  responseId: string,
  reviewerId: string,
): boolean {
  return list(tenantId).some((a) =>
    a.entries.some(
      (e) =>
        e.responseId === responseId &&
        e.reviewerId === reviewerId &&
        currentStatus(tenantId, a, e) !== 'completed',
    ),
  );
}
