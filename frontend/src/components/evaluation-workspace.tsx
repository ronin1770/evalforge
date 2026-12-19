'use client';
import * as Dialog from '@radix-ui/react-dialog';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import {
  assignment,
  demoSeed,
  emptyDraft,
  errorsFor,
  parseDraft,
  storageKey,
  submittedCount,
  type Criterion,
  type CriterionValue,
  type EvaluationDraft,
  type EvaluationAssignment,
} from '@/lib/evaluation';
import { Button } from '@/components/ui/button';
import { canSubmit, runs, task } from '@/lib/assignments';
import { fixtures as rubricFixtures } from '@/lib/rubrics';
import { submissionDetail } from '@/lib/human-evaluations';
import type { Role } from '@/lib/tenant';
import {
  blindResponse,
  presentationOrder,
  responseLabel,
} from '@/lib/blind-review';
function Scoring({
  criterion,
  value,
  disabled,
  error,
  onChange,
}: {
  criterion: Criterion;
  value: CriterionValue | undefined;
  disabled: boolean;
  error?: string;
  onChange: (value: CriterionValue) => void;
}) {
  const options: { value: CriterionValue; label: string }[] =
    criterion.type === 'numeric_1_5'
      ? [1, 2, 3, 4, 5].map((n) => ({ value: n, label: `${n}` }))
      : [
          { value: 'pass', label: 'Pass' },
          { value: 'fail', label: 'Fail' },
        ];
  return (
    <fieldset
      className="panel p-4"
      aria-describedby={error ? `${criterion.id}-error` : undefined}
    >
      <legend className="font-semibold">
        {criterion.label}
        {criterion.required && <span aria-label="required"> *</span>}
      </legend>
      {criterion.description && (
        <p className="muted text-sm">{criterion.description}</p>
      )}
      <p className="muted text-xs">
        {criterion.type === 'numeric_1_5' ? 'Score 1–5' : 'Pass or Fail'} ·{' '}
        {value == null ? 'Unset' : 'Selected: ' + value}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        {options.map((option) => (
          <label
            key={String(option.value)}
            className={`cursor-pointer rounded-lg border px-3 py-2 ${value === option.value ? 'border-[var(--accent)] bg-[var(--accent)] text-white' : 'border-[var(--border)]'}`}
          >
            <input
              type="radio"
              name={criterion.id}
              value={String(option.value)}
              checked={value === option.value}
              disabled={disabled}
              onChange={() => onChange(option.value)}
              className="mr-2 accent-[var(--accent)]"
            />
            {option.label}
          </label>
        ))}
      </div>
      {error && (
        <p
          id={`${criterion.id}-error`}
          role="alert"
          className="mt-2 text-red-700"
        >
          {error}
        </p>
      )}
    </fieldset>
  );
}
export function EvaluationWorkspace({
  itemId,
  tenantId,
  reviewerId,
  runId,
  assignmentId,
  viewerId,
  role,
  readOnlySubmission = false,
}: {
  itemId: string;
  tenantId?: string;
  reviewerId?: string;
  runId?: string;
  assignmentId?: string;
  viewerId?: string;
  role?: Role;
  readOnlySubmission?: boolean;
}) {
  const submission =
    readOnlySubmission && tenantId && viewerId && role && assignmentId
      ? submissionDetail(tenantId, viewerId, role, assignmentId, itemId)
      : undefined;
  const effectiveReviewerId = submission?.entry.reviewerId ?? reviewerId;
  const assignedTask =
    typeof window !== 'undefined' &&
    tenantId &&
    effectiveReviewerId &&
    assignmentId
      ? task(tenantId, effectiveReviewerId, assignmentId, itemId)
      : undefined;
  const fixtureRun =
    tenantId && (assignedTask?.assignment.runId || runId)
      ? runs(tenantId).find(
          (r) => r.id === (assignedTask?.assignment.runId || runId),
        )
      : undefined;
  const rawAssignment: EvaluationAssignment =
    tenantId && effectiveReviewerId
      ? {
          ...assignment,
          tenantId,
          evaluatorId: effectiveReviewerId,
          runId: fixtureRun?.id ?? assignment.runId,
          id:
            fixtureRun?.id === assignment.runId
              ? assignment.id
              : (fixtureRun?.id ?? assignment.id),
          items:
            fixtureRun && fixtureRun.id !== assignment.runId
              ? fixtureRun.responses.map((r) => ({
                  id: r.id,
                  datasetItemId: r.id,
                  prompt: r.preview,
                  modelResponse: r.preview,
                  responseStatus: r.eligible
                    ? ('completed' as const)
                    : ('failed' as const),
                  provider: 'Demo provider',
                  modelId: r.model,
                }))
              : assignment.items,
        }
      : assignment;
  const order = assignedTask
    ? presentationOrder(assignedTask.assignment)
    : rawAssignment.items.map((item) => item.id);
  const staleOrder = order.some(
    (id) => !rawAssignment.items.some((item) => item.id === id),
  );
  const a: EvaluationAssignment = {
    ...rawAssignment,
    items: order.flatMap((id, index) => {
      const source = rawAssignment.items.find((item) => item.id === id);
      return source
        ? [
            blindResponse(
              source,
              assignedTask
                ? responseLabel(assignedTask.assignment, id)
                : `Response ${String.fromCharCode(65 + index)}`,
            ),
          ]
        : [];
    }),
  };
  const [drafts, setDrafts] = useState<Record<string, EvaluationDraft>>({});
  const [ready, setReady] = useState(false);
  const [warning, setWarning] = useState('');
  const [notice, setNotice] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [confirm, setConfirm] = useState(false);
  const [corruptItems, setCorruptItems] = useState<string[]>([]);
  const index = a.items.findIndex((item) => item.id === itemId);
  const item = a.items[index];
  const draft = drafts[itemId] ?? emptyDraft(itemId);
  const readOnly =
    readOnlySubmission ||
    draft.status === 'submitted' ||
    assignedTask?.status === 'completed';
  useEffect(() => {
    const loaded: Record<string, EvaluationDraft> = {};
    let recovery = '';
    const corrupt: string[] = [];
    for (const item of a.items) {
      let saved: string | null = null;
      try {
        saved = localStorage.getItem(storageKey(a, item.id));
      } catch {
        recovery =
          'Browser storage is unavailable. Changes last only for this session.';
      }
      const parsed = parseDraft(saved, a, item.id);
      if (saved !== null && !parsed) {
        recovery =
          'Saved work could not be loaded. Start Fresh will delete it after confirmation.';
        corrupt.push(item.id);
      }
      loaded[item.id] =
        (readOnlySubmission && item.id === itemId
          ? submission?.draft
          : undefined) ??
        parsed ??
        ((reviewerId &&
          reviewerId !== 'demo-evaluator' &&
          assignedTask?.status !== 'completed') ||
        a.runId !== assignment.runId ||
        saved !== null
          ? undefined
          : demoSeed[item.id]) ??
        emptyDraft(item.id);
    }
    queueMicrotask(() => {
      setDrafts(loaded);
      setWarning(recovery);
      setCorruptItems(corrupt);
      setReady(true);
    });
  }, []);
  function persist(next: EvaluationDraft, message: string) {
    try {
      localStorage.setItem(storageKey(a, next.itemId), JSON.stringify(next));
      setDrafts((current) => ({ ...current, [next.itemId]: next }));
      window.dispatchEvent(new Event('evalforge-evaluation-change'));
      setNotice(message);
    } catch {
      setWarning(
        'Browser storage is unavailable. Evaluation was not submitted.',
      );
      setNotice('Save failed. Please retry.');
    }
  }
  function update(changes: Partial<EvaluationDraft>) {
    if (readOnly || corruptItems.includes(itemId)) return;
    const next = {
      ...draft,
      ...changes,
      status: 'draft' as const,
      updatedAt: new Date().toISOString(),
    };
    setDrafts((current) => ({ ...current, [itemId]: next }));
    setNotice('Unsaved changes');
  }
  function save() {
    if (!readOnly && !corruptItems.includes(itemId))
      persist(
        { ...draft, status: 'draft', updatedAt: new Date().toISOString() },
        'Draft saved in this browser.',
      );
  }
  function navigate() {
    if (notice === 'Unsaved changes' && draft.status !== 'submitted') save();
  }
  function submit() {
    if (readOnly || corruptItems.includes(itemId)) return;
    const found = errorsFor(a, draft);
    setErrors(found);
    if (!Object.keys(found).length) setConfirm(true);
  }
  function finish() {
    if (
      tenantId &&
      reviewerId &&
      (!assignedTask || !canSubmit(tenantId, itemId, reviewerId))
    ) {
      setWarning(
        'Assignment ownership changed. This reviewer can no longer submit this response. Refresh your queue.',
      );
      setConfirm(false);
      return;
    }
    const rubricVersionId = tenantId
      ? runs(tenantId).find((r) => r.id === a.runId)?.rubricVersionId
      : undefined;
    if (tenantId && (!effectiveReviewerId || !rubricVersionId)) {
      setWarning(
        'Submission details are incomplete. Evaluation was not submitted.',
      );
      setConfirm(false);
      return;
    }
    const now = new Date().toISOString();
    persist(
      {
        ...draft,
        status: 'submitted',
        updatedAt: now,
        submittedAt: now,
        reviewerId: effectiveReviewerId,
        rubricVersionId,
      },
      'Demo evaluation submitted in this browser. Not submitted to server.',
    );
    setConfirm(false);
  }
  function reset() {
    for (const item of a.items) {
      try {
        localStorage.removeItem(storageKey(a, item.id));
      } catch {
        /* session still resets */
      }
    }
    setDrafts(
      Object.fromEntries(
        a.items.map((item) => [
          item.id,
          demoSeed[item.id] ?? emptyDraft(item.id),
        ]),
      ),
    );
    setNotice('Demo fixtures reset.');
    setErrors({});
  }
  if (staleOrder)
    return (
      <p role="alert">
        An assigned response is unavailable. Refresh your queue or ask a
        workspace manager to repair this demo assignment.
      </p>
    );
  if (ready && readOnlySubmission && !submission)
    return (
      <p role="alert" className="panel p-5">
        Submission details are unavailable.
      </p>
    );
  if (ready && tenantId && reviewerId && (!assignmentId || !assignedTask))
    return (
      <p role="alert" className="panel p-5">
        This response is unavailable to you.{' '}
        <Link
          href={`/t/${encodeURIComponent(tenantId)}/queue`}
          className="underline"
        >
          Return to your evaluation queue
        </Link>
        .
      </p>
    );
  return (
    <div className="min-h-screen bg-[var(--surface)] text-[var(--ink)]">
      <header className="border-b border-[var(--border)] bg-[var(--panel)] px-4 py-4">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3">
          <Link href="/" className="font-bold">
            EvalForge
          </Link>
          <span className="rounded-full bg-blue-100 px-3 py-1 text-sm text-blue-900">
            Demo workspace · no server submission
          </span>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-6xl p-4 md:p-6">
        <nav aria-label="Breadcrumb" className="text-sm">
          <Link href="/" className="underline">
            Home
          </Link>{' '}
          / Demo evaluation
        </nav>
        <h1 className="mt-3 text-2xl font-bold">Evaluation Workspace</h1>
        <p className="muted mt-2 text-sm">
          {a.datasetName} · {a.experimentName} · Run {a.runId}
        </p>
        {tenantId && (
          <p className="muted text-sm">
            Rubric:{' '}
            {submission?.rubricName ??
              rubricFixtures(tenantId).versions.find(
                (v) =>
                  v.id ===
                    (submission?.draft.rubricVersionId ??
                      runs(tenantId).find((r) => r.id === a.runId)
                        ?.rubricVersionId) && v.status === 'published',
              )?.name ??
              'Unavailable'}{' '}
            · v{submission?.rubricVersion ?? 1}
          </p>
        )}
        {submission && (
          <p className="muted text-sm">
            Reviewer: {submission.entry.reviewerId} · Submitted:{' '}
            {submission.draft.submittedAt}
          </p>
        )}
        {tenantId && (
          <Link
            href={
              readOnlySubmission
                ? `/t/${encodeURIComponent(tenantId)}/human-evaluations/history`
                : `/t/${encodeURIComponent(tenantId)}/queue`
            }
            className="underline"
          >
            {readOnlySubmission ? 'Back to history' : 'Back to queue'}
          </Link>
        )}
        {!ready ? (
          <p role="status" className="panel mt-6 p-6">
            Loading demo evaluation…
          </p>
        ) : !item ? (
          <div className="panel mt-6 p-6">
            <h2 className="font-bold">Item not found</h2>
            <p>This demo item is unavailable.</p>
            <Link
              href={`/demo/evaluation/${a.items[0]?.id ?? ''}`}
              className="underline"
            >
              Open first item
            </Link>
          </div>
        ) : (
          <>
            <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
              <p>
                {'label' in item ? String(item.label) : `Response ${index + 1}`}{' '}
                · {index + 1} of {a.items.length}
              </p>
              <span className="rounded-full border border-[var(--border)] px-3 py-1 text-sm">
                {draft.status.replace('_', ' ')}
              </span>
            </div>
            <progress
              aria-label="Submitted evaluation progress"
              className="mt-2 w-full accent-[var(--accent)]"
              value={submittedCount(drafts, a)}
              max={a.items.length}
            />
            <p className="muted text-sm">
              {submittedCount(drafts, a)} of {a.items.length} submitted in this
              browser
            </p>
            {warning && (
              <p
                role="status"
                className="mt-3 rounded-lg bg-amber-100 p-3 text-amber-950"
              >
                {warning}
              </p>
            )}
            {!readOnly && corruptItems.includes(itemId) && (
              <button
                className="mt-3 rounded border px-3 py-2"
                onClick={() => {
                  if (
                    !window.confirm(
                      'Delete the incompatible saved draft and start fresh?',
                    )
                  )
                    return;
                  localStorage.removeItem(storageKey(a, itemId));
                  setDrafts((current) => ({
                    ...current,
                    [itemId]: emptyDraft(itemId),
                  }));
                  setCorruptItems((current) =>
                    current.filter((id) => id !== itemId),
                  );
                  setWarning('');
                  window.dispatchEvent(
                    new Event('evalforge-evaluation-change'),
                  );
                }}
              >
                Start Fresh
              </button>
            )}
            {notice && (
              <p role="status" className="mt-3 text-sm">
                {notice}
              </p>
            )}
            {readOnly && (
              <p className="mt-3 rounded-lg bg-blue-100 p-3 text-blue-950">
                Demo / not submitted to server. Submitted{' '}
                {draft.submittedAt
                  ? new Date(draft.submittedAt).toLocaleString()
                  : ''}
                . Editing is locked.
              </p>
            )}
            <div className="mt-6 grid gap-5 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
              <div className="min-w-0 space-y-4">
                <section className="panel p-5">
                  <h2 className="text-lg font-bold">Prompt</h2>
                  <p className="mt-2 whitespace-pre-wrap break-words">
                    {item.prompt}
                  </p>
                  <h3 className="mt-5 font-semibold">Context</h3>
                  <p className="mt-1 whitespace-pre-wrap break-words">
                    {item.context || 'Not provided'}
                  </p>
                  <h3 className="mt-5 font-semibold">Reference response</h3>
                  <p className="mt-1 whitespace-pre-wrap break-words">
                    {item.referenceResponse || 'Not provided'}
                  </p>
                </section>
                <section className="panel p-5">
                  <h2 className="text-lg font-bold">
                    {'label' in item ? String(item.label) : 'Response'}
                  </h2>
                  <p className="muted text-sm">Status: {item.responseStatus}</p>
                  <p className="mt-3 whitespace-pre-wrap break-words">
                    {item.modelResponse || 'No response text available.'}
                  </p>
                  {item.responseStatus !== 'completed' && (
                    <p className="mt-2 text-sm">
                      This response did not complete. Score only what can be
                      assessed from the available information.
                    </p>
                  )}
                </section>
              </div>
              <div className="min-w-0 space-y-4">
                <section>
                  <h2 className="mb-3 text-lg font-bold">Criteria</h2>
                  <div className="space-y-4">
                    {a.criteria.map((c) => (
                      <Scoring
                        key={c.id}
                        criterion={c}
                        value={draft.scores[c.id]}
                        disabled={readOnly || corruptItems.includes(itemId)}
                        error={errors[c.id]}
                        onChange={(value) => {
                          update({
                            scores: { ...draft.scores, [c.id]: value },
                          });
                          setErrors((old) => ({ ...old, [c.id]: '' }));
                        }}
                      />
                    ))}
                  </div>
                </section>
                <section className="panel p-4">
                  <label htmlFor="feedback" className="font-semibold">
                    Evaluator feedback{a.feedbackRequired && ' *'}
                  </label>
                  <textarea
                    id="feedback"
                    className="mt-2 min-h-32 w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] p-3"
                    value={draft.feedback}
                    disabled={readOnly || corruptItems.includes(itemId)}
                    aria-invalid={!!errors.feedback}
                    aria-describedby={
                      errors.feedback ? 'feedback-error' : undefined
                    }
                    onChange={(event) => {
                      update({ feedback: event.target.value });
                      setErrors((old) => ({ ...old, feedback: '' }));
                    }}
                  />
                  {errors.feedback && (
                    <p
                      id="feedback-error"
                      role="alert"
                      className="text-red-700"
                    >
                      {errors.feedback}
                    </p>
                  )}
                </section>
              </div>
            </div>
            <div className="mt-6 flex flex-wrap gap-3 border-t border-[var(--border)] py-5">
              {!tenantId && (
                <Link
                  onClick={navigate}
                  aria-disabled={index === 0}
                  tabIndex={index === 0 ? -1 : 0}
                  href={
                    index > 0
                      ? `/demo/evaluation/${a.items[index - 1].id}`
                      : '#'
                  }
                  className={`rounded-lg border px-4 py-2 ${index === 0 ? 'pointer-events-none opacity-50' : ''}`}
                >
                  Previous
                </Link>
              )}
              {!tenantId && (
                <Link
                  onClick={navigate}
                  aria-disabled={index === a.items.length - 1}
                  tabIndex={index === a.items.length - 1 ? -1 : 0}
                  href={
                    index < a.items.length - 1
                      ? `/demo/evaluation/${a.items[index + 1].id}`
                      : '#'
                  }
                  className={`rounded-lg border px-4 py-2 ${index === a.items.length - 1 ? 'pointer-events-none opacity-50' : ''}`}
                >
                  Next
                </Link>
              )}
              {!readOnly && (
                <Button
                  disabled={readOnly || corruptItems.includes(itemId)}
                  onClick={save}
                >
                  Save draft
                </Button>
              )}
              {!readOnly && (
                <Button
                  disabled={readOnly || corruptItems.includes(itemId)}
                  onClick={submit}
                >
                  Submit evaluation
                </Button>
              )}
            </div>
            <Dialog.Root open={confirm} onOpenChange={setConfirm}>
              <Dialog.Portal>
                <Dialog.Overlay className="fixed inset-0 z-40 bg-black/60" />
                <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(90vw,28rem)] -translate-x-1/2 -translate-y-1/2 rounded-xl bg-[var(--panel)] p-6 shadow-xl">
                  <Dialog.Title className="text-xl font-bold">
                    Confirm evaluation
                  </Dialog.Title>
                  <Dialog.Description className="mt-2">
                    Submit this item as a demo? It will be read-only and saved
                    only in this browser. Nothing is submitted to the server.
                  </Dialog.Description>
                  <div className="mt-5 flex gap-3">
                    <Dialog.Close className="rounded-lg border px-4 py-2">
                      Cancel
                    </Dialog.Close>
                    <Button onClick={finish}>Confirm demo submission</Button>
                  </div>
                </Dialog.Content>
              </Dialog.Portal>
            </Dialog.Root>
          </>
        )}
        {process.env.NODE_ENV === 'development' && !readOnly && (
          <button
            type="button"
            className="muted mt-8 text-sm underline"
            onClick={reset}
          >
            Reset demo fixtures
          </button>
        )}
      </main>
    </div>
  );
}
