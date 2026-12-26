'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import {
  evaluationRequest,
  type Page,
  type QueueItem,
} from '@/lib/evaluation-api';
import { errorMessage } from '@/lib/api';

export function ServerQueueApp({ tenantId }: { tenantId: string }) {
  const [items, setItems] = useState<QueueItem[]>([]);
  const [summary, setSummary] = useState<{
    pending: number;
    submitted: number;
    in_progress: number;
  } | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState('');
  const load = useCallback(
    async (next?: string | null) => {
      setLoading(true);
      try {
        const [page, counts] = await Promise.all([
          evaluationRequest<Page<QueueItem>>(
            tenantId,
            `evaluation-queue/tasks?limit=25${filter ? `&status=${filter}` : ''}${next ? `&cursor=${encodeURIComponent(next)}` : ''}`,
          ),
          evaluationRequest<{
            pending: number;
            submitted: number;
            in_progress: number;
          }>(tenantId, 'evaluation-queue/summary'),
        ]);
        setItems(
          next ? (previous) => [...previous, ...page.items] : page.items,
        );
        setCursor(page.next_cursor);
        setSummary(counts);
        setError('');
      } catch (cause) {
        setError(errorMessage(cause));
      } finally {
        setLoading(false);
      }
    },
    [tenantId, filter],
  );
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);
  return (
    <section className="space-y-5">
      <h1 className="text-2xl font-bold">My evaluation queue</h1>
      <p className="text-sm">
        Structured model and provider details are hidden. Prompt and response
        text may identify a model.
      </p>
      {summary && (
        <p>
          {summary.pending} pending · {summary.in_progress} in progress ·{' '}
          {summary.submitted} submitted
        </p>
      )}
      <label>
        Status{' '}
        <select
          className="rounded border p-2"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        >
          <option value="">All</option>
          <option value="pending">Pending</option>
          <option value="in_progress">In progress</option>
          <option value="submitted">Submitted</option>
        </select>
      </label>
      {error && (
        <p role="alert">
          {error}{' '}
          <button className="underline" onClick={() => void load()}>
            Retry
          </button>
        </p>
      )}
      {!loading && !items.length && <p>No assigned responses.</p>}
      <div className="space-y-2">
        {items.map((item) =>
          item.status === 'submitted' && !item.submission_id ? (
            <div className="panel p-4" key={item.task_id} role="alert">
              <strong>{item.neutral_label}</strong>
              <p>
                Submitted review unavailable. Refresh My Queue to try again.
              </p>
            </div>
          ) : (
            <Link
              className="panel block p-4"
              key={item.task_id}
              href={
                item.status === 'submitted'
                  ? `/t/${encodeURIComponent(tenantId)}/evaluations/history/${encodeURIComponent(item.submission_id!)}`
                  : `/t/${encodeURIComponent(tenantId)}/evaluation/${encodeURIComponent(item.task_id)}`
              }
            >
              <strong>{item.neutral_label}</strong>
              <p>
                {item.rubric.name} v{item.rubric.version} · {item.status}
              </p>
            </Link>
          ),
        )}
      </div>
      {cursor && (
        <button
          className="rounded border p-2"
          disabled={loading}
          onClick={() => void load(cursor)}
        >
          Load more
        </button>
      )}
    </section>
  );
}
