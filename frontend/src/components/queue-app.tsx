'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { initialize, key, type Status } from '@/lib/assignments';
import { queueTasks, selectTasks, type QueueTask } from '@/lib/queue';
import type { Role } from '@/lib/tenant';
import { responseLabel } from '@/lib/blind-review';

export function QueueApp({
  tenantId,
  userId,
  role,
}: {
  tenantId: string;
  userId: string;
  role: Role;
}) {
  const [tasks, setTasks] = useState<QueueTask[]>([]);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState<Status | 'all'>('all');
  const [page, setPage] = useState(1);
  useEffect(() => {
    function refresh() {
      try {
        initialize(tenantId, userId);
        setTasks(queueTasks(tenantId, userId));
        setError('');
      } catch (e) {
        setError((e as Error).message);
      }
      setReady(true);
    }
    const onStorage = (e: StorageEvent) => {
      if (e.key === key(tenantId) || e.key?.includes('evaluation')) refresh();
    };
    queueMicrotask(refresh);
    window.addEventListener('storage', onStorage);
    window.addEventListener('evalforge-assignments-change', refresh);
    window.addEventListener('evalforge-evaluation-change', refresh);
    window.addEventListener('focus', refresh);
    return () => {
      window.removeEventListener('storage', onStorage);
      window.removeEventListener('evalforge-assignments-change', refresh);
      window.removeEventListener('evalforge-evaluation-change', refresh);
      window.removeEventListener('focus', refresh);
    };
  }, [tenantId, userId]);
  if (role === 'viewer')
    return <p role="alert">Evaluation queue is unavailable to viewers.</p>;
  if (!ready) return <p role="status">Loading evaluation queue…</p>;
  if (error) return <p role="alert">{error}</p>;
  const selected = selectTasks(tasks, search, filter, page);
  const counts = {
    pending: tasks.filter((t) => t.status === 'pending').length,
    in_progress: tasks.filter((t) => t.status === 'in_progress').length,
    completed: tasks.filter((t) => t.status === 'completed').length,
  };
  return (
    <section className="space-y-5">
      <header>
        <h1 className="text-2xl font-bold">My Evaluation Queue</h1>
        <p>Responses assigned to you in this workspace.</p>
        <div className="mt-2 flex gap-4 underline">
          <Link href={`/t/${encodeURIComponent(tenantId)}/human-evaluations`}>
            Overview
          </Link>
          <Link
            href={`/t/${encodeURIComponent(tenantId)}/human-evaluations/history`}
          >
            Submission history
          </Link>
        </div>
      </header>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {[
          ['Assigned', tasks.length],
          ['Not Started', counts.pending],
          ['In Progress', counts.in_progress],
          ['Submitted', counts.completed],
        ].map(([label, count]) => (
          <div className="panel p-4" key={label}>
            <p>{label}</p>
            <p className="text-2xl font-bold">{count}</p>
          </div>
        ))}
      </div>
      <p className="text-sm">
        Summary counts include all your tasks, regardless of search and filter.
      </p>
      <div className="flex flex-wrap gap-3">
        <label>
          Search{' '}
          <input
            className="rounded border p-2"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Response, run, or dataset"
          />
        </label>
        <label>
          Status{' '}
          <select
            className="rounded border p-2"
            value={filter}
            onChange={(e) => {
              setFilter(e.target.value as Status | 'all');
              setPage(1);
            }}
          >
            <option value="all">All</option>
            <option value="pending">Not Started</option>
            <option value="in_progress">In Progress</option>
            <option value="completed">Submitted</option>
          </select>
        </label>
      </div>
      {!tasks.length ? (
        <p className="panel p-5">No assigned responses.</p>
      ) : !selected.total ? (
        <div className="panel p-5">
          No tasks match.{' '}
          <button
            className="underline"
            onClick={() => {
              setSearch('');
              setFilter('all');
              setPage(1);
            }}
          >
            Clear filters
          </button>
        </div>
      ) : (
        <div className="space-y-3">
          {selected.rows.map((t) => {
            const href = `/t/${encodeURIComponent(tenantId)}/evaluation/${encodeURIComponent(t.entry.responseId)}?assignmentId=${encodeURIComponent(t.assignment.id)}&runId=${encodeURIComponent(t.assignment.runId)}`;
            const action =
              t.status === 'completed'
                ? 'View Evaluation'
                : t.draftState === 'valid'
                  ? 'Resume Draft'
                  : t.status === 'in_progress'
                    ? 'Continue Evaluation'
                    : t.draftState === 'corrupt'
                      ? 'Open Evaluation'
                      : 'Start Evaluation';
            return (
              <article
                className="panel grid gap-2 p-4 md:grid-cols-[2fr_2fr_1fr_auto] md:items-center"
                key={`${t.assignment.id}-${t.entry.responseId}`}
              >
                <div>
                  <strong>
                    {responseLabel(t.assignment, t.entry.responseId)}
                  </strong>
                  <p>
                    {t.runName} · {t.datasetName}
                  </p>
                  <p className="text-sm">
                    {t.rubricName} {t.rubricVersion}
                  </p>
                </div>
                <div className="text-sm">
                  <p>
                    Assigned:{' '}
                    {new Date(t.assignment.createdAt).toLocaleDateString()}
                  </p>
                  <p>
                    Last activity: {new Date(t.updatedAt).toLocaleDateString()}
                  </p>
                  {t.entry.completedAt && (
                    <p>
                      Submitted:{' '}
                      {new Date(t.entry.completedAt).toLocaleDateString()}
                    </p>
                  )}
                </div>
                <span>
                  {t.status === 'completed'
                    ? 'Submitted'
                    : t.status === 'in_progress'
                      ? 'In Progress'
                      : 'Not Started'}
                </span>
                {t.available ? (
                  <Link className="underline" href={href}>
                    {action}
                  </Link>
                ) : (
                  <span role="status">Task context unavailable</span>
                )}
              </article>
            );
          })}
        </div>
      )}
      {selected.pages > 1 && (
        <nav aria-label="Queue pages" className="flex items-center gap-3">
          <button
            disabled={selected.page === 1}
            onClick={() => setPage(selected.page - 1)}
          >
            Previous
          </button>
          <span>
            Page {selected.page} of {selected.pages}
          </span>
          <button
            disabled={selected.page === selected.pages}
            onClick={() => setPage(selected.page + 1)}
          >
            Next
          </button>
        </nav>
      )}
    </section>
  );
}
