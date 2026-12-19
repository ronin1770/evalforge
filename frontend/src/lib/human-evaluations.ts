import {
  initialize,
  list,
  runs,
  type Assignment,
  type Entry,
} from './assignments';
import {
  assignment as base,
  parseDraft,
  storageKey,
  type EvaluationDraft,
} from './evaluation';
import { fixtures, parseStore, storageKey as rubricKey } from './rubrics';
import type { Role } from './tenant';

export type Submission = {
  assignment: Assignment;
  entry: Entry;
  draft: EvaluationDraft;
  runName: string;
  datasetName: string;
  rubricName: string;
  rubricVersion: number;
};
export type TaskRow = {
  assignment: Assignment;
  entry: Entry;
  submission?: Submission;
  status: 'pending' | 'in_progress' | 'submitted' | 'unavailable';
};
export function visibleTasks(
  tenantId: string,
  userId: string,
  role: Role,
): TaskRow[] {
  if (
    !tenantId ||
    !userId ||
    !['owner', 'admin', 'evaluator', 'viewer'].includes(role)
  )
    return [];
  const allRuns = runs(tenantId);
  const rubricStore =
    parseStore(localStorage.getItem(rubricKey(tenantId)), tenantId) ??
    fixtures(tenantId);
  const seen = new Set<string>();
  return list(tenantId).flatMap((assignment) =>
    assignment.entries.flatMap((entry) => {
      if (
        assignment.tenantId !== tenantId ||
        (role === 'evaluator' && entry.reviewerId !== userId)
      )
        return [];
      const identity = `${assignment.id}:${entry.responseId}`;
      if (seen.has(identity)) return [];
      seen.add(identity);
      const run = allRuns.find((r) => r.id === assignment.runId);
      const evaluation = {
        ...base,
        id: assignment.runId === base.runId ? base.id : assignment.runId,
        tenantId,
        evaluatorId: entry.reviewerId,
        runId: assignment.runId,
      };
      const raw = localStorage.getItem(
        storageKey(evaluation, entry.responseId),
      );
      const draft = parseDraft(raw, evaluation, entry.responseId);
      const rubric = rubricStore.versions.find(
        (v) => v.id === draft?.rubricVersionId && v.status === 'published',
      );
      const valid =
        entry.status === 'completed' &&
        draft?.status === 'submitted' &&
        draft.reviewerId === entry.reviewerId &&
        draft.rubricVersionId === run?.rubricVersionId &&
        !!rubric &&
        !!draft.submittedAt;
      const submission: Submission | undefined =
        valid && draft && run && rubric
          ? {
              assignment,
              entry,
              draft,
              runName: run.name,
              datasetName: run.datasetName,
              rubricName: rubric.name,
              rubricVersion: rubric.version,
            }
          : undefined;
      return [
        {
          assignment,
          entry,
          submission,
          status: submission
            ? ('submitted' as const)
            : entry.status === 'completed'
              ? ('unavailable' as const)
              : entry.status,
        },
      ];
    }),
  );
}
export function metrics(tasks: TaskRow[]) {
  const assigned = tasks.length;
  const pending = tasks.filter((t) => t.status === 'pending').length;
  const inProgress = tasks.filter((t) => t.status === 'in_progress').length;
  const submitted = tasks.filter((t) => t.status === 'submitted').length;
  const unavailable = tasks.filter((t) => t.status === 'unavailable').length;
  return {
    assigned,
    pending,
    inProgress,
    submitted,
    unavailable,
    completionPercent: assigned ? Math.round((submitted / assigned) * 100) : 0,
  };
}
export function visibleSubmissions(
  tenantId: string,
  userId: string,
  role: Role,
) {
  return visibleTasks(tenantId, userId, role).flatMap((t) =>
    t.submission ? [t.submission] : [],
  );
}
export function submissionDetail(
  tenantId: string,
  userId: string,
  role: Role,
  assignmentId: string,
  responseId: string,
) {
  if (typeof window === 'undefined') return undefined;
  initialize(tenantId, userId);
  return visibleSubmissions(tenantId, userId, role).find(
    (s) =>
      s.assignment.id === assignmentId && s.entry.responseId === responseId,
  );
}
