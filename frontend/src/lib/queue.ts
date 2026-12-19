import { responseLabel } from './blind-review';
import {
  queue,
  runs,
  type Assignment,
  type Entry,
  type Status,
} from './assignments';
import {
  assignment as evaluation,
  demoSeed,
  parseDraft,
  storageKey,
} from './evaluation';
import {
  fixtures as rubricFixtures,
  parseStore,
  storageKey as rubricKey,
} from './rubrics';

export type QueueTask = {
  assignment: Assignment;
  entry: Entry;
  status: Status;
  runName: string;
  datasetName: string;
  rubricName: string;
  rubricVersion: string;
  updatedAt: string;
  draftState: 'none' | 'valid' | 'corrupt';
  available: boolean;
};
export const rank: Record<Status, number> = {
  in_progress: 0,
  pending: 1,
  completed: 2,
};
export function queueTasks(tenantId: string, reviewerId: string): QueueTask[] {
  const allRuns = runs(tenantId);
  const rubricStore =
    parseStore(localStorage.getItem(rubricKey(tenantId)), tenantId) ??
    rubricFixtures(tenantId);
  return queue(tenantId, reviewerId).map(
    ({ assignment: a, entry: e, status }) => {
      const run = allRuns.find((r) => r.id === a.runId);
      const rubric = rubricStore.versions.find(
        (v) => v.status === 'published' && v.id === run?.rubricVersionId,
      );
      const response = run?.responses.find((r) => r.id === e.responseId);
      const draftAssignment = {
        ...evaluation,
        tenantId,
        evaluatorId: reviewerId,
        id: a.runId === evaluation.runId ? evaluation.id : a.runId,
        runId: a.runId,
      };
      const raw = localStorage.getItem(
        storageKey(draftAssignment, e.responseId),
      );
      const draft =
        parseDraft(raw, draftAssignment, e.responseId) ??
        (reviewerId === 'demo-evaluator' ? demoSeed[e.responseId] : undefined);
      return {
        assignment: a,
        entry: e,
        status,
        runName: run?.name ?? 'Unavailable run',
        datasetName: run?.datasetName ?? 'Unavailable dataset',
        rubricName: rubric?.name ?? 'Unavailable rubric',
        rubricVersion: rubric ? `v${rubric.version}` : '',
        updatedAt: draft?.updatedAt || a.updatedAt,
        draftState:
          raw !== null && !parseDraft(raw, draftAssignment, e.responseId)
            ? 'corrupt'
            : draft?.status === 'draft'
              ? 'valid'
              : 'none',
        available: !!response && !!rubric,
      };
    },
  );
}
export function selectTasks(
  items: QueueTask[],
  search: string,
  filter: Status | 'all',
  page: number,
) {
  const q = search.trim().toLowerCase();
  const filtered = items
    .filter(
      (item) =>
        (filter === 'all' || item.status === filter) &&
        `${responseLabel(item.assignment, item.entry.responseId)} ${item.runName} ${item.datasetName}`
          .toLowerCase()
          .includes(q),
    )
    .sort(
      (a, b) =>
        rank[a.status] - rank[b.status] ||
        b.updatedAt.localeCompare(a.updatedAt) ||
        a.assignment.id.localeCompare(b.assignment.id) ||
        a.assignment.presentationOrder!.indexOf(a.entry.responseId) -
          b.assignment.presentationOrder!.indexOf(b.entry.responseId),
    );
  const pages = Math.max(1, Math.ceil(filtered.length / 10));
  const currentPage = Math.min(Math.max(page, 1), pages);
  return {
    total: filtered.length,
    pages,
    page: currentPage,
    rows: filtered.slice((currentPage - 1) * 10, currentPage * 10),
  };
}
