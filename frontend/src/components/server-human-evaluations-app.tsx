'use client';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { errorMessage } from '@/lib/api';
import { evaluationAllPages, evaluationRequest } from '@/lib/evaluation-api';
import type { Role } from '@/lib/tenant';
type History = {
  submission_id: string;
  task_id: string;
  neutral_label: string;
  submitted_at: string;
  rubric: { name: string; version: number };
};
type Progress = { remaining_tasks: number; submitted_tasks: number };
export function ServerHumanEvaluationsApp({
  tenantId,
  role,
  history = false,
}: {
  tenantId: string;
  userId: string;
  role: Role;
  history?: boolean;
}) {
  const [rows, setRows] = useState<History[]>([]);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const canReview = role !== 'viewer';
  const canManage = role === 'owner' || role === 'admin';
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [submissions, counts] = await Promise.all([
        canReview
          ? evaluationAllPages<History>(tenantId, 'evaluation-history')
          : Promise.resolve([]),
        !history && canManage
          ? evaluationRequest<Progress>(tenantId, 'evaluation-progress')
          : Promise.resolve(null),
      ]);
      setRows(submissions);
      setProgress(counts);
      setError('');
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setLoading(false);
    }
  }, [tenantId, history, canReview, canManage]);
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);
  const base = `/t/${encodeURIComponent(tenantId)}`;
  return (
    <section className="space-y-4">
      <h2 className="text-xl font-bold">
        {history ? 'Submission history' : 'Human evaluations'}
      </h2>
      <nav className="flex gap-4 underline">
        <Link href={`${base}/queue`}>My queue</Link>
        <Link href={`${base}/human-evaluations/history`}>My history</Link>
        {canManage && <Link href={`${base}/assignments`}>Assignments</Link>}
      </nav>
      {loading && <p role="status">Loading evaluations…</p>}
      {error && (
        <p role="alert">
          {error}{' '}
          <button className="underline" onClick={() => void load()}>
            Retry
          </button>
        </p>
      )}
      {progress && (
        <p>
          Server progress: {progress.submitted_tasks} submitted ·{' '}
          {progress.remaining_tasks} remaining
        </p>
      )}
      {!loading && !error && !canReview && (
        <p>Review history is available to reviewers.</p>
      )}
      {!loading && !error && canReview && !rows.length && (
        <p>No submitted evaluations yet.</p>
      )}
      {rows.map((row) => (
        <article className="panel p-3" key={row.submission_id}>
          <Link
            className="underline"
            href={`${base}/evaluations/history/${encodeURIComponent(row.submission_id)}`}
          >
            {row.neutral_label}
          </Link>
          <p>
            {row.rubric.name} v{row.rubric.version} ·{' '}
            {new Date(row.submitted_at).toLocaleString()}
          </p>
        </article>
      ))}
    </section>
  );
}
