'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { initialize } from '@/lib/assignments';
import {
  metrics,
  visibleTasks,
  visibleSubmissions,
  type Submission,
} from '@/lib/human-evaluations';
import type { Role } from '@/lib/tenant';
import { responseLabel } from '@/lib/blind-review';

export function HumanEvaluationsApp({
  tenantId,
  userId,
  role,
  history = false,
}: {
  tenantId: string;
  userId: string;
  role: Role;
  history?: boolean;
}) {
  const [ready, setReady] = useState(false);
  const [error, setError] = useState('');
  const [rows, setRows] = useState<Submission[]>([]);
  const [counts, setCounts] = useState({
    assigned: 0,
    pending: 0,
    inProgress: 0,
    submitted: 0,
    unavailable: 0,
    completionPercent: 0,
  });
  const [reviewer, setReviewer] = useState('');
  const [run, setRun] = useState('');
  const [dataset, setDataset] = useState('');
  const [rubric, setRubric] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [page, setPage] = useState(1);
  function refresh() {
    try {
      initialize(tenantId, userId);
      setCounts(metrics(visibleTasks(tenantId, userId, role)));
      setRows(visibleSubmissions(tenantId, userId, role));
      setError('');
    } catch (e) {
      setError((e as Error).message);
    }
    setReady(true);
  }
  useEffect(() => {
    queueMicrotask(refresh);
    window.addEventListener('focus', refresh);
    window.addEventListener('storage', refresh);
    window.addEventListener('evalforge-evaluation-change', refresh);
    return () => {
      window.removeEventListener('focus', refresh);
      window.removeEventListener('storage', refresh);
      window.removeEventListener('evalforge-evaluation-change', refresh);
    };
  }, [tenantId, userId, role]);
  const base = `/t/${encodeURIComponent(tenantId)}/human-evaluations`;
  if (!ready)
    return (
      <div role="status" className="panel p-6">
        Loading human evaluations…
      </div>
    );
  if (error)
    return (
      <div role="alert" className="panel p-6">
        {error}{' '}
        <button onClick={refresh} className="underline">
          Retry
        </button>
      </div>
    );
  const filtered = rows
    .filter(
      (s) =>
        (!reviewer ||
          s.entry.reviewerId.toLowerCase().includes(reviewer.toLowerCase())) &&
        (!run || s.runName.toLowerCase().includes(run.toLowerCase())) &&
        (!dataset ||
          s.datasetName.toLowerCase().includes(dataset.toLowerCase())) &&
        (!rubric ||
          s.rubricName.toLowerCase().includes(rubric.toLowerCase())) &&
        (!from || (s.draft.submittedAt ?? '').slice(0, 10) >= from) &&
        (!to || (s.draft.submittedAt ?? '').slice(0, 10) <= to),
    )
    .sort(
      (a, b) =>
        (b.draft.submittedAt ?? '').localeCompare(a.draft.submittedAt ?? '') ||
        a.assignment.id.localeCompare(b.assignment.id),
    );
  const pages = Math.max(1, Math.ceil(filtered.length / 10));
  const current = Math.min(page, pages);
  return (
    <section className="space-y-5">
      <header>
        <h1 className="text-2xl font-bold">
          {history ? 'Submission History' : 'Human Evaluation Overview'}
        </h1>
        <p>
          {role === 'evaluator'
            ? 'My evaluations'
            : 'Tenant-wide · records in this browser'}
        </p>
      </header>
      <nav className="flex gap-4 underline">
        <Link href={base}>Overview</Link>
        <Link href={`${base}/history`}>History</Link>
        {role !== 'viewer' && (
          <Link href={`/t/${encodeURIComponent(tenantId)}/queue`}>
            My Evaluation Queue
          </Link>
        )}
      </nav>
      {!history ? (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {[
              ['Assigned', counts.assigned],
              ['Pending', counts.pending],
              ['In progress', counts.inProgress],
              ['Submitted', counts.submitted],
              ['Unavailable details', counts.unavailable],
            ].map(([label, value]) => (
              <div className="panel p-4" key={label}>
                <p>{label}</p>
                <strong className="text-2xl">{value}</strong>
              </div>
            ))}
          </div>
          <progress
            aria-label="Evaluation completion"
            value={counts.submitted}
            max={counts.assigned || 1}
            className="w-full"
          />
          <p>
            {counts.assigned
              ? `${counts.completionPercent}% complete · ${counts.submitted} of ${counts.assigned} tasks submitted`
              : 'No assigned evaluations yet.'}
          </p>
        </>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {role !== 'evaluator' && (
              <label>
                Reviewer
                <input
                  className="block w-full border p-2"
                  value={reviewer}
                  onChange={(e) => {
                    setReviewer(e.target.value);
                    setPage(1);
                  }}
                />
              </label>
            )}
            {[
              ['Run', run, setRun],
              ['Dataset', dataset, setDataset],
              ['Rubric', rubric, setRubric],
            ].map(([label, value, setter]) => (
              <label key={label as string}>
                {label as string}
                <input
                  className="block w-full border p-2"
                  value={value as string}
                  onChange={(e) => {
                    (setter as (v: string) => void)(e.target.value);
                    setPage(1);
                  }}
                />
              </label>
            ))}
            <label>
              From
              <input
                type="date"
                className="block w-full border p-2"
                value={from}
                onChange={(e) => {
                  setFrom(e.target.value);
                  setPage(1);
                }}
              />
            </label>
            <label>
              To
              <input
                type="date"
                className="block w-full border p-2"
                value={to}
                onChange={(e) => {
                  setTo(e.target.value);
                  setPage(1);
                }}
              />
            </label>
          </div>
          {!rows.length ? (
            <p>No submitted evaluations in this browser.</p>
          ) : !filtered.length ? (
            <p>No submissions match these filters.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left">
                <thead>
                  <tr>
                    <th>Response</th>
                    <th>Run</th>
                    <th>Dataset</th>
                    <th>Rubric</th>
                    <th>Submitted</th>
                    {role !== 'evaluator' && <th>Reviewer</th>}
                  </tr>
                </thead>
                <tbody>
                  {filtered.slice((current - 1) * 10, current * 10).map((s) => (
                    <tr
                      className="border-t"
                      key={`${s.assignment.id}:${s.entry.responseId}`}
                    >
                      <td>
                        <Link
                          className="underline"
                          href={`/t/${encodeURIComponent(tenantId)}/evaluation/${encodeURIComponent(s.entry.responseId)}?assignmentId=${encodeURIComponent(s.assignment.id)}&mode=submission`}
                        >
                          {responseLabel(s.assignment, s.entry.responseId)}
                        </Link>
                      </td>
                      <td>{s.runName}</td>
                      <td>{s.datasetName}</td>
                      <td>
                        {s.rubricName} v{s.rubricVersion}
                      </td>
                      <td>{s.draft.submittedAt}</td>
                      {role !== 'evaluator' && <td>{s.entry.reviewerId}</td>}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {pages > 1 && (
            <div className="flex gap-3">
              <button
                disabled={current <= 1}
                onClick={() => setPage(current - 1)}
              >
                Previous
              </button>
              <span>
                Page {current} of {pages}
              </span>
              <button
                disabled={current >= pages}
                onClick={() => setPage(current + 1)}
              >
                Next
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
