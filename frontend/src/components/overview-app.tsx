'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { errorMessage, normalizeError } from '@/lib/api';
import { evaluationRequest } from '@/lib/evaluation-api';
import type { Role } from '@/lib/tenant';

type Summary = {
  experiments: { total: number };
  runs: {
    total: number;
    pending: number;
    running: number;
    completed: number;
    failed: number;
    cancelled: number;
  };
};
type Activity = {
  type: 'run' | 'review_submission';
  resource_id: string;
  occurred_at: string;
  status: string | null;
  href: string | null;
};
type Progress = {
  total_tasks: number;
  submitted_tasks: number;
  remaining_tasks: number;
  completion_percent: number;
};
type Result<T> = { value: T | null; error: string };
const empty = <T,>(): Result<T> => ({ value: null, error: '' });

async function overviewRequest<T>(
  tenantId: string,
  resource: string,
): Promise<T> {
  const response = await fetch(
    `/api/overview/${encodeURIComponent(tenantId)}/${resource}`,
    { credentials: 'same-origin', cache: 'no-store' },
  );
  if (!response.ok) throw normalizeError(response.status);
  return response.json() as Promise<T>;
}

export function OverviewApp({
  tenantId,
  role,
}: {
  tenantId: string;
  role: Role;
}) {
  const manager = role === 'owner' || role === 'admin';
  const [summary, setSummary] = useState<Result<Summary>>(empty);
  const [activity, setActivity] = useState<Result<Activity[]>>(empty);
  const [progress, setProgress] = useState<Result<Progress>>(empty);
  const [loading, setLoading] = useState(true);
  const [refreshed, setRefreshed] = useState<Date | null>(null);
  const load = useCallback(async () => {
    setLoading(true);
    const requests = await Promise.allSettled([
      overviewRequest<Summary>(tenantId, 'summary'),
      overviewRequest<{ items: Activity[] }>(tenantId, 'activity?limit=10'),
      manager
        ? evaluationRequest<Progress>(tenantId, 'evaluation-progress')
        : Promise.resolve(null),
    ]);
    const [counts, events, reviews] = requests;
    setSummary(
      counts.status === 'fulfilled'
        ? { value: counts.value, error: '' }
        : { value: null, error: errorMessage(counts.reason) },
    );
    setActivity(
      events.status === 'fulfilled'
        ? { value: events.value.items, error: '' }
        : { value: null, error: errorMessage(events.reason) },
    );
    if (manager)
      setProgress(
        reviews.status === 'fulfilled'
          ? { value: reviews.value, error: '' }
          : { value: null, error: errorMessage(reviews.reason) },
      );
    setRefreshed(new Date());
    setLoading(false);
  }, [tenantId, manager]);
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);
  const base = `/t/${encodeURIComponent(tenantId)}`;
  const runCounts = summary.value?.runs;
  return (
    <section className="space-y-6" aria-busy={loading}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Overview</h1>
          <p className="text-sm">Workspace activity and progress</p>
        </div>
        <div className="flex flex-wrap gap-3">
          {manager && (
            <Link className="underline" href={`${base}/evaluations/new`}>
              Create Evaluation
            </Link>
          )}
          <Link className="underline" href={`${base}/experiments`}>
            Experiments
          </Link>
          {manager && (
            <Link className="underline" href={`${base}/assignments`}>
              Assignments
            </Link>
          )}
          <button
            className="underline disabled:opacity-50"
            onClick={() => void load()}
            disabled={loading}
          >
            Refresh
          </button>
        </div>
      </div>
      {refreshed && (
        <p className="text-sm">
          Checked {refreshed.toLocaleString()} · Refresh for current data
        </p>
      )}
      {loading && !refreshed && (
        <p role="status" className="panel animate-pulse p-6">
          Loading overview…
        </p>
      )}
      {summary.error && <p role="alert">Metrics: {summary.error}</p>}
      {summary.value && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <article className="panel p-5">
            <h2>Experiments</h2>
            <strong className="text-3xl">
              {summary.value.experiments.total}
            </strong>
          </article>
          <article className="panel p-5">
            <h2>Runs</h2>
            <strong className="text-3xl">{runCounts?.total}</strong>
          </article>
          <article className="panel p-5">
            <h2>Active runs</h2>
            <strong className="text-3xl">
              {(runCounts?.pending ?? 0) + (runCounts?.running ?? 0)}
            </strong>
            <p className="text-sm">
              {runCounts?.pending} pending · {runCounts?.running} running
            </p>
          </article>
          <article className="panel p-5">
            <h2>Completed runs</h2>
            <strong className="text-3xl">{runCounts?.completed}</strong>
            <p className="text-sm">
              {runCounts?.failed} failed · {runCounts?.cancelled} cancelled
            </p>
          </article>
        </div>
      )}
      {!loading && summary.value?.experiments.total === 0 && (
        <p>No experiments yet.</p>
      )}
      {manager && (
        <div className="panel p-5">
          <h2 className="font-semibold">Review completion</h2>
          {progress.error && <p role="alert">{progress.error}</p>}
          {progress.value && (
            <p>
              {progress.value.submitted_tasks} of {progress.value.total_tasks}{' '}
              eligible tasks submitted ({progress.value.completion_percent}%)
            </p>
          )}
          {!loading && progress.value?.total_tasks === 0 && (
            <p>No eligible review tasks.</p>
          )}
          {progress.value && (
            <p>
              {progress.value.remaining_tasks} review tasks awaiting submission
            </p>
          )}
          <p className="text-sm">
            Cancelled tasks are excluded; reassigned pending tasks count once
            under their current reviewer.
          </p>
        </div>
      )}
      <div className="panel p-5">
        <h2 className="font-semibold">Recent activity</h2>
        {activity.error && <p role="alert">{activity.error}</p>}
        {!loading && activity.value?.length === 0 && <p>No recent activity.</p>}
        <ul className="mt-3 space-y-3">
          {activity.value?.map((item) => (
            <li
              key={`${item.type}:${item.resource_id}`}
              className="border-b border-[var(--border)] pb-2"
            >
              {item.href ? (
                <Link className="underline" href={item.href}>
                  Run · {item.status}
                </Link>
              ) : (
                <span>Review submitted</span>
              )}
              <time className="ml-2 text-sm" dateTime={item.occurred_at}>
                {new Date(item.occurred_at).toLocaleString()}
              </time>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
