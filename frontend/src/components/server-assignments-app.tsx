'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  evaluationAllPages,
  evaluationRequest,
  jsonRequest,
  type Assignment,
  type Task,
} from '@/lib/evaluation-api';
import { ApiError, errorMessage } from '@/lib/api';

type Eligible = {
  response_id: string;
  run_id: string;
  dataset_item_id: string;
};
type Reviewer = { user_id: string; role: string };
type Version = { id: string; name: string; version: number };

export function ServerAssignmentsApp({
  tenantId,
  parts,
}: {
  tenantId: string;
  parts: string[];
}) {
  const router = useRouter();
  const createKey = useRef(crypto.randomUUID());
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [eligible, setEligible] = useState<Eligible[]>([]);
  const [reviewers, setReviewers] = useState<Reviewer[]>([]);
  const [versions, setVersions] = useState<Version[]>([]);
  const [runId, setRunId] = useState('');
  const [reviewerId, setReviewerId] = useState('');
  const [versionId, setVersionId] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [detail, setDetail] = useState<Assignment | null>(null);
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const id = parts[0];
  const base = `/t/${encodeURIComponent(tenantId)}/assignments`;

  const refresh = useCallback(async () => {
    try {
      const [a, e, r, v] = await Promise.all([
        evaluationAllPages<Assignment>(tenantId, 'evaluation-assignments'),
        evaluationAllPages<Eligible>(tenantId, 'evaluation-eligible-responses'),
        evaluationAllPages<Reviewer>(tenantId, 'evaluation-reviewers'),
        evaluationAllPages<Version>(tenantId, 'published-rubrics'),
      ]);
      setAssignments(a);
      setEligible(e);
      setReviewers(r);
      setVersions(v);
      setError('');
      setConflict(false);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setReady(true);
    }
  }, [tenantId]);

  useEffect(() => {
    queueMicrotask(() => void refresh());
  }, [refresh]);
  useEffect(() => {
    if (!versionId) return;
    void evaluationAllPages<Eligible>(
      tenantId,
      `evaluation-eligible-responses?rubric_version_id=${encodeURIComponent(versionId)}`,
    )
      .then(setEligible)
      .catch((cause) => setError(errorMessage(cause)));
  }, [tenantId, versionId]);
  useEffect(() => {
    if (!id || id === 'new') return;
    void evaluationRequest<Assignment>(
      tenantId,
      `evaluation-assignments/${encodeURIComponent(id)}`,
    )
      .then(setDetail)
      .catch((cause) => setError(errorMessage(cause)));
  }, [tenantId, id]);

  async function create() {
    if (!runId || !reviewerId || !versionId || !selected.length) return;
    setBusy(true);
    try {
      await evaluationRequest(
        tenantId,
        'evaluation-assignments',
        jsonRequest(
          'POST',
          {
            run_id: runId,
            rubric_version_id: versionId,
            items: selected.map((response_id) => ({
              response_id,
              reviewer_id: reviewerId,
            })),
          },
          createKey.current,
        ),
      );
      createKey.current = crypto.randomUUID();
      setSelected([]);
      await refresh();
      router.push(base);
    } catch (cause) {
      setError(errorMessage(cause));
      setConflict(cause instanceof ApiError && cause.kind === 'conflict');
    } finally {
      setBusy(false);
    }
  }

  async function reassign(taskId: string, nextReviewer: string) {
    if (!detail || !nextReviewer) return;
    setBusy(true);
    try {
      const moved = await evaluationRequest<Task>(
        tenantId,
        `evaluation-assignments/${detail.id}/tasks/${taskId}/reassign`,
        jsonRequest('POST', {
          reviewer_id: nextReviewer,
          expected_revision: detail.revision,
          reason: 'Manager reassignment',
        }),
      );
      setDetail(null);
      await refresh();
      router.push(`${base}/${moved.assignment_id}`);
    } catch (cause) {
      setError(errorMessage(cause));
      setConflict(cause instanceof ApiError && cause.kind === 'conflict');
    } finally {
      setBusy(false);
    }
  }

  if (!ready) return <p role="status">Loading assignments…</p>;
  return (
    <section className="space-y-5">
      <h1 className="text-2xl font-bold">Evaluation assignments</h1>
      <p className="text-sm">
        Blind review hides structured model and provider details. Response
        content may identify a model.
      </p>
      {error && (
        <p role="alert">
          {error}{' '}
          {conflict && (
            <>
              Your selections remain here. Reload the server version before
              retrying.{' '}
            </>
          )}
          <button
            className="underline"
            onClick={() => {
              void refresh();
              if (id && id !== 'new')
                void evaluationRequest<Assignment>(
                  tenantId,
                  `evaluation-assignments/${encodeURIComponent(id)}`,
                )
                  .then(setDetail)
                  .catch((cause) => setError(errorMessage(cause)));
            }}
          >
            Reload
          </button>
        </p>
      )}
      <nav className="flex gap-4 underline">
        <Link href={base}>Assignments</Link>
        <Link href={`${base}/new`}>Create assignment</Link>
      </nav>
      {id === 'new' ? (
        <div className="panel space-y-4 p-5">
          <label className="block">
            Run{' '}
            <select
              className="block w-full rounded border p-2"
              value={runId}
              onChange={(e) => {
                setRunId(e.target.value);
                setSelected([]);
              }}
            >
              <option value="">Select a run</option>
              {[...new Set(eligible.map((item) => item.run_id))].map((run) => (
                <option key={run} value={run}>
                  {run}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            Published rubric{' '}
            <select
              className="block w-full rounded border p-2"
              value={versionId}
              onChange={(e) => setVersionId(e.target.value)}
            >
              <option value="">Select a rubric</option>
              {versions.map((version) => (
                <option key={version.id} value={version.id}>
                  {version.name} v{version.version}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            Reviewer{' '}
            <select
              className="block w-full rounded border p-2"
              value={reviewerId}
              onChange={(e) => setReviewerId(e.target.value)}
            >
              <option value="">Select a reviewer</option>
              {reviewers.map((reviewer) => (
                <option key={reviewer.user_id} value={reviewer.user_id}>
                  {reviewer.user_id} ({reviewer.role})
                </option>
              ))}
            </select>
          </label>
          <fieldset>
            <legend>Eligible responses</legend>
            <div className="max-h-64 overflow-auto">
              {eligible
                .filter((item) => item.run_id === runId)
                .map((item) => (
                  <label className="block p-1" key={item.response_id}>
                    <input
                      type="checkbox"
                      checked={selected.includes(item.response_id)}
                      onChange={(e) =>
                        setSelected(
                          e.target.checked
                            ? [...selected, item.response_id]
                            : selected.filter((id) => id !== item.response_id),
                        )
                      }
                    />{' '}
                    {item.response_id}
                  </label>
                ))}
            </div>
          </fieldset>
          <button
            className="rounded border p-2"
            disabled={busy || !selected.length || !reviewerId || !versionId}
            onClick={create}
          >
            Create assignment
          </button>
        </div>
      ) : id ? (
        <div className="panel space-y-3 p-5">
          {!detail ? (
            <p>Loading assignment…</p>
          ) : (
            <>
              <h2>Assignment {detail.id}</h2>
              <p>
                {detail.submitted_count} of {detail.task_count} submitted
              </p>
              {detail.tasks?.map((task) => (
                <div className="border-t p-2" key={task.id}>
                  <p>
                    {task.neutral_label} · {task.state} · reviewer{' '}
                    {task.reviewer_id}
                  </p>
                  {task.state === 'pending' && (
                    <label>
                      Reassign to{' '}
                      <select
                        disabled={busy}
                        defaultValue=""
                        onChange={(e) => void reassign(task.id, e.target.value)}
                      >
                        <option value="">Select</option>
                        {reviewers
                          .filter((r) => r.user_id !== task.reviewer_id)
                          .map((r) => (
                            <option key={r.user_id} value={r.user_id}>
                              {r.user_id}
                            </option>
                          ))}
                      </select>
                    </label>
                  )}
                </div>
              ))}
            </>
          )}
        </div>
      ) : (
        <div className="space-y-2">
          {assignments.map((assignment) => (
            <Link
              className="panel block p-4"
              href={`${base}/${assignment.id}`}
              key={assignment.id}
            >
              <strong>{assignment.id}</strong>
              <p>
                {assignment.status} · {assignment.submitted_count}/
                {assignment.task_count} submitted
              </p>
            </Link>
          ))}
          {!assignments.length && <p>No assignments yet.</p>}
        </div>
      )}
    </section>
  );
}
