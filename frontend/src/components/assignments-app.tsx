'use client';
import * as Dialog from '@radix-ui/react-dialog';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import type { Role } from '@/lib/tenant';
import {
  completed,
  initialize,
  create,
  currentStatus,
  key,
  list,
  queue,
  reassign,
  reviewers,
  runs,
  status,
  type Assignment,
} from '@/lib/assignments';

export function AssignmentsApp({
  tenantId,
  userId,
  role,
  parts,
}: {
  tenantId: string;
  userId: string;
  role: Role;
  parts: string[];
}) {
  const router = useRouter();
  const manage = role === 'owner' || role === 'admin';
  const base = `/t/${encodeURIComponent(tenantId)}/assignments`;
  const [rows, setRows] = useState<Assignment[]>([]);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [runId, setRunId] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [reviewerId, setReviewerId] = useState('');
  const [query, setQuery] = useState('');
  const [filterRun, setFilterRun] = useState('');
  const [filterReviewer, setFilterReviewer] = useState('');
  const [filterStatus, setFilterStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState('');
  const [dialogOpen, setDialogOpen] = useState(false);
  function refresh() {
    try {
      initialize(tenantId, userId);
      setRows(list(tenantId));
      setError('');
    } catch (e) {
      setError((e as Error).message);
    }
    setReady(true);
  }
  useEffect(() => {
    queueMicrotask(refresh);
    const onStorage = (e: StorageEvent) => {
      if (e.key === key(tenantId)) refresh();
    };
    window.addEventListener('storage', onStorage);
    window.addEventListener('evalforge-assignments-change', refresh);
    return () => {
      window.removeEventListener('storage', onStorage);
      window.removeEventListener('evalforge-assignments-change', refresh);
    };
  }, [tenantId]);
  const people = reviewers(tenantId);
  const availableRuns = runs(tenantId);
  const run = availableRuns.find((r) => r.id === runId);
  const assigned = new Set(
    rows.flatMap((a) => a.entries.map((e) => e.responseId)),
  );
  const visible =
    run?.responses.filter((r) =>
      `${r.id} ${r.model} ${r.preview}`
        .toLowerCase()
        .includes(query.toLowerCase()),
    ) ?? [];
  const eligibleVisible = visible.filter(
    (r) => r.eligible && !assigned.has(r.id),
  );
  const id = parts[0];
  const detail =
    id && id !== 'new' && id !== 'queue'
      ? rows.find((a) => a.id === id)
      : undefined;
  const label = (reviewer: string) =>
    people.find((p) => p.id === reviewer)?.name ?? reviewer;
  const link = (responseId: string, runId: string) =>
    `/t/${encodeURIComponent(tenantId)}/evaluation/${encodeURIComponent(responseId)}?runId=${encodeURIComponent(runId)}`;
  if (role === 'evaluator' && id !== 'queue')
    return <p role="alert">Assignments are available to workspace managers.</p>;
  if (id === 'new' && !manage)
    return <p role="alert">You cannot create assignments.</p>;
  if (!ready) return <p role="status">Loading assignments…</p>;
  if (error)
    return (
      <div role="alert" className="panel p-5">
        <p>{error}</p>
        <button className="underline" onClick={refresh}>
          Retry
        </button>{' '}
        <button
          className="underline"
          onClick={() => {
            localStorage.removeItem(key(tenantId));
            refresh();
          }}
        >
          Clear this tenant’s demo data
        </button>
      </div>
    );
  if (id === 'queue') {
    if (role === 'viewer')
      return <p role="alert">Evaluation queue is unavailable to viewers.</p>;
    const items = queue(tenantId, userId);
    return (
      <section className="space-y-4">
        <h2 className="text-xl font-bold">My Evaluation Queue</h2>
        <p>Assigned responses for this workspace.</p>
        {items.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Response</th>
                  <th>Assignment</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {items.map(({ assignment: a, entry: e, status: s }) => (
                  <tr className="border-t" key={`${a.id}-${e.responseId}`}>
                    <td>{a.runId}</td>
                    <td>{e.responseId}</td>
                    <td>
                      <Link className="underline" href={`${base}/${a.id}`}>
                        {a.id}
                      </Link>
                    </td>
                    <td>{s}</td>
                    <td>
                      {s === 'completed' ? (
                        'Completed'
                      ) : (
                        <Link
                          className="underline"
                          href={link(e.responseId, a.runId)}
                        >
                          Review
                        </Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="panel p-5">No assigned responses.</p>
        )}
      </section>
    );
  }
  if (id === 'new')
    return (
      <section className="max-w-4xl space-y-5">
        <h2 className="text-xl font-bold">Create Assignment</h2>
        <label className="block">
          Run
          <select
            className="mt-1 block w-full rounded border p-2"
            value={runId}
            onChange={(e) => {
              if (
                selected.length &&
                !window.confirm(
                  'Changing runs clears the selected responses. Continue?',
                )
              )
                return;
              setRunId(e.target.value);
              setSelected([]);
            }}
          >
            <option value="">Select a run</option>
            {availableRuns.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name} · {r.id} · {r.responses.length} responses
              </option>
            ))}
          </select>
        </label>
        {run && (
          <>
            <label className="block">
              Search responses
              <input
                className="mt-1 block w-full rounded border p-2"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <div className="flex gap-4">
              <button
                className="underline"
                onClick={() =>
                  setSelected([
                    ...new Set([
                      ...selected,
                      ...eligibleVisible.map((r) => r.id),
                    ]),
                  ])
                }
              >
                Select all eligible visible
              </button>
              <button className="underline" onClick={() => setSelected([])}>
                Clear selection
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left">
                <thead>
                  <tr>
                    <th>Select</th>
                    <th>Response</th>
                    <th>Model</th>
                    <th>Preview</th>
                    <th>Eligibility</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((r) => (
                    <tr className="border-t" key={r.id}>
                      <td>
                        <input
                          aria-label={`Select ${r.id}`}
                          type="checkbox"
                          disabled={!r.eligible || assigned.has(r.id)}
                          checked={selected.includes(r.id)}
                          onChange={(e) =>
                            setSelected(
                              e.target.checked
                                ? [...selected, r.id]
                                : selected.filter((x) => x !== r.id),
                            )
                          }
                        />
                      </td>
                      <td>{r.id}</td>
                      <td>{r.model}</td>
                      <td>{r.preview.slice(0, 90)}</td>
                      <td>
                        {assigned.has(r.id)
                          ? 'Assigned'
                          : r.eligible
                            ? 'Eligible'
                            : 'Ineligible'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
        <label className="block">
          Reviewer
          <select
            className="mt-1 block w-full rounded border p-2"
            value={reviewerId}
            onChange={(e) => setReviewerId(e.target.value)}
          >
            <option value="">Select a reviewer</option>
            {people
              .filter((p) => p.active)
              .map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ·{' '}
                  {
                    queue(tenantId, p.id).filter(
                      (x) => x.status !== 'completed',
                    ).length
                  }{' '}
                  outstanding
                </option>
              ))}
          </select>
        </label>
        <div className="panel p-4">
          <h3 className="font-semibold">Review</h3>
          <p>
            Run: {run?.name ?? 'None'} · Reviewer: {label(reviewerId)} ·{' '}
            {selected.length} responses
          </p>
          <p className="text-sm">
            {selected.join(', ') || 'No responses selected'}
          </p>
        </div>
        {notice && <p role="alert">{notice}</p>}
        <button
          disabled={busy}
          className="rounded bg-[var(--accent)] px-4 py-2 text-white disabled:opacity-50"
          onClick={() => {
            if (!runId || !selected.length || !reviewerId) {
              setNotice('Select a run, eligible responses, and a reviewer.');
              return;
            }
            setBusy(true);
            try {
              const a = create(tenantId, userId, runId, selected, reviewerId);
              router.push(`${base}/${a.id}`);
            } catch (e) {
              setNotice((e as Error).message);
              refresh();
            } finally {
              setBusy(false);
            }
          }}
        >
          Create Assignment
        </button>
      </section>
    );
  if (id && !detail)
    return <p role="alert">Assignment not found in this workspace.</p>;
  if (detail) {
    const a = detail;
    const outstanding = a.entries.filter(
      (e) => currentStatus(tenantId, a, e) !== 'completed',
    );
    const owners = [...new Set(outstanding.map((e) => e.reviewerId))];
    return (
      <section className="space-y-5">
        <Link className="underline" href={base}>
          ← Assignments
        </Link>
        <h2 className="text-xl font-bold">{a.id}</h2>
        <p>
          Run {a.runId} · Initial reviewer {label(a.reviewerId)} · {status(a)}
        </p>
        <p>
          Created {new Date(a.createdAt).toLocaleString()} · Updated{' '}
          {new Date(a.updatedAt).toLocaleString()}
        </p>
        <progress
          aria-label="Assignment progress"
          value={completed(a)}
          max={a.entries.length}
          className="w-full"
        />
        <p>
          {completed(a)} completed · {outstanding.length} outstanding ·{' '}
          {a.entries.length} total
        </p>
        {manage && (
          <>
            <Dialog.Root open={dialogOpen} onOpenChange={setDialogOpen}>
              <Dialog.Trigger
                disabled={!outstanding.length}
                className="rounded border p-2 disabled:opacity-50"
              >
                Reassign Outstanding
              </Dialog.Trigger>
              <Dialog.Portal>
                <Dialog.Overlay className="fixed inset-0 bg-black/50" />
                <Dialog.Content className="fixed left-1/2 top-1/2 w-[min(90vw,32rem)] -translate-x-1/2 -translate-y-1/2 rounded bg-[var(--panel)] p-6 text-[var(--ink)] shadow-xl">
                  <Dialog.Title className="text-lg font-bold">
                    Reassign Outstanding
                  </Dialog.Title>
                  <Dialog.Description>
                    Move {outstanding.length} outstanding responses (
                    {outstanding.map((e) => e.responseId).join(', ')}) from{' '}
                    {owners.map(label).join(', ')}. Completed evaluations remain
                    with their original reviewer.
                  </Dialog.Description>
                  <label className="mt-4 block">
                    New reviewer
                    <select
                      className="mt-1 block w-full rounded border p-2"
                      value={target}
                      onChange={(e) => setTarget(e.target.value)}
                    >
                      <option value="">Select a reviewer</option>
                      {people
                        .filter((p) => p.active && !owners.includes(p.id))
                        .map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name}
                          </option>
                        ))}
                    </select>
                  </label>
                  {notice && <p role="alert">{notice}</p>}
                  <div className="mt-5 flex gap-3">
                    <button
                      disabled={!target || busy}
                      className="rounded bg-[var(--accent)] px-3 py-2 text-white disabled:opacity-50"
                      onClick={() => {
                        setBusy(true);
                        try {
                          reassign(tenantId, a.id, userId, target, a.updatedAt);
                          setDialogOpen(false);
                          setTarget('');
                          setNotice('Outstanding responses reassigned.');
                          refresh();
                        } catch (e) {
                          setNotice((e as Error).message);
                          refresh();
                        } finally {
                          setBusy(false);
                        }
                      }}
                    >
                      Confirm reassignment
                    </button>
                    <Dialog.Close className="underline">Cancel</Dialog.Close>
                  </div>
                </Dialog.Content>
              </Dialog.Portal>
            </Dialog.Root>
            {!outstanding.length && (
              <p>All responses are completed; there is no work to reassign.</p>
            )}
          </>
        )}
        {notice && !dialogOpen && <p role="status">{notice}</p>}
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead>
              <tr>
                <th>Response</th>
                <th>Model</th>
                <th>Status</th>
                <th>Reviewer</th>
                <th>Last activity</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {a.entries.map((e) => {
                const s = currentStatus(tenantId, a, e);
                return (
                  <tr className="border-t" key={e.responseId}>
                    <td>{e.responseId}</td>
                    <td>
                      {
                        availableRuns
                          .find((r) => r.id === a.runId)
                          ?.responses.find((r) => r.id === e.responseId)?.model
                      }
                    </td>
                    <td>{s}</td>
                    <td>{label(e.reviewerId)}</td>
                    <td>
                      {e.completedAt
                        ? new Date(e.completedAt).toLocaleString()
                        : '—'}
                    </td>
                    <td>
                      {e.reviewerId === userId && s !== 'completed' ? (
                        <Link
                          className="underline"
                          href={link(e.responseId, a.runId)}
                        >
                          Open Evaluation
                        </Link>
                      ) : (
                        '—'
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <h3 className="font-bold">Activity</h3>
        <ol className="space-y-2">
          {a.events.map((ev) => (
            <li key={ev.id} className="panel p-3">
              {ev.type} ·{' '}
              {ev.fromReviewerId ? `${label(ev.fromReviewerId)} → ` : ''}
              {label(ev.toReviewerId)} · {ev.responseIds.join(', ')} ·{' '}
              {new Date(ev.timestamp).toLocaleString()}
            </li>
          ))}
        </ol>
      </section>
    );
  }
  const shown = rows.filter(
    (a) =>
      (!filterRun || a.runId === filterRun) &&
      (!filterReviewer ||
        a.entries.some((e) => e.reviewerId === filterReviewer)) &&
      (!filterStatus || status(a) === filterStatus),
  );
  return (
    <section className="space-y-5">
      <div className="flex items-center justify-between">
        <p>Manage manual response assignments and reviewer progress.</p>
        {manage && (
          <Link
            className="rounded bg-[var(--accent)] px-3 py-2 text-white"
            href={`${base}/new`}
          >
            Create Assignment
          </Link>
        )}
      </div>
      <div className="grid gap-3 sm:grid-cols-4">
        {(['Total', 'Pending', 'In progress', 'Completed'] as const).map(
          (label, i) => (
            <div className="panel p-4" key={label}>
              <strong className="block text-2xl">
                {i === 0
                  ? rows.length
                  : rows.filter(
                      (a) =>
                        status(a) ===
                        ['', 'pending', 'in_progress', 'completed'][i],
                    ).length}
              </strong>
              {label}
            </div>
          ),
        )}
      </div>
      <div className="flex flex-wrap gap-3">
        <label>
          Run
          <select
            value={filterRun}
            onChange={(e) => setFilterRun(e.target.value)}
            className="ml-2 rounded border p-2"
          >
            <option value="">All</option>
            {availableRuns.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Reviewer
          <select
            value={filterReviewer}
            onChange={(e) => setFilterReviewer(e.target.value)}
            className="ml-2 rounded border p-2"
          >
            <option value="">All</option>
            {people.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Status
          <select
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="ml-2 rounded border p-2"
          >
            <option value="">All</option>
            <option value="pending">Pending</option>
            <option value="in_progress">In progress</option>
            <option value="completed">Completed</option>
          </select>
        </label>
        <button
          className="underline"
          onClick={() => {
            setFilterRun('');
            setFilterReviewer('');
            setFilterStatus('');
          }}
        >
          Clear filters
        </button>
      </div>
      {shown.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead>
              <tr>
                <th>Assignment</th>
                <th>Run</th>
                <th>Reviewer</th>
                <th>Responses</th>
                <th>Completed</th>
                <th>Progress</th>
                <th>Status</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((a) => (
                <tr className="border-t" key={a.id}>
                  <td>
                    <Link className="underline" href={`${base}/${a.id}`}>
                      {a.id}
                    </Link>
                  </td>
                  <td>{a.runId}</td>
                  <td>
                    {new Set(a.entries.map((e) => e.reviewerId)).size > 1
                      ? 'Multiple reviewers (history)'
                      : label(a.entries[0].reviewerId)}
                  </td>
                  <td>{a.entries.length}</td>
                  <td>{completed(a)}</td>
                  <td>
                    {Math.round((100 * completed(a)) / a.entries.length)}%
                  </td>
                  <td>{status(a)}</td>
                  <td>{new Date(a.updatedAt).toLocaleDateString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="panel p-5">
          {rows.length
            ? 'No assignments match these filters.'
            : 'No assignments yet.'}
        </p>
      )}
    </section>
  );
}
