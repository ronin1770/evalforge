'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { ApiError, errorMessage } from '@/lib/api';
import { evaluationRequest } from '@/lib/evaluation-api';

type Criterion = {
  key: string;
  label: string;
  options?: { id: string; label: string }[];
};
type SubmittedScore = {
  criterion_key: string;
  value?: string | number | null;
  selected_option_id?: string;
  rationale?: string | null;
};
type Submission = {
  submission_id: string;
  neutral_label: string;
  submitted_at: string;
  rubric: { name: string; version: number };
  prompt?: string | null;
  context?: string | null;
  response_text?: string | null;
  criteria?: Criterion[];
  scores?: SubmittedScore[];
  feedback?: string | null;
};

function scoreLabel(score: SubmittedScore, criterion: Criterion): string {
  if (score.selected_option_id) {
    return (
      criterion.options?.find(
        (option) => option.id === score.selected_option_id,
      )?.label ?? 'Submitted option unavailable'
    );
  }
  if (score.value === 'not_applicable') return 'Not applicable';
  if (score.value === 'unable_to_verify') return 'Unable to verify';
  if (score.value === 'pass') return 'Pass';
  if (score.value === 'fail') return 'Fail';
  return score.value == null ? 'No score submitted' : String(score.value);
}

export function SubmissionDetail({
  tenantId,
  submissionId,
}: {
  tenantId: string;
  submissionId: string;
}) {
  const [detail, setDetail] = useState<Submission | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await evaluationRequest<Submission>(
        tenantId,
        `evaluation-history/${encodeURIComponent(submissionId)}`,
      );
      setDetail(result);
    } catch (cause) {
      setDetail(null);
      setError(cause);
    } finally {
      setLoading(false);
    }
  }, [tenantId, submissionId]);
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);

  const base = `/t/${encodeURIComponent(tenantId)}`;
  const navigation = (
    <nav aria-label="Submission navigation" className="flex flex-wrap gap-4">
      <Link className="underline" href={`${base}/my-queue`}>
        Back to My Queue
      </Link>
      <Link className="underline" href={`${base}/human-evaluations/history`}>
        Back to History
      </Link>
    </nav>
  );
  if (loading)
    return (
      <section className="space-y-4">
        {navigation}
        <p role="status">Loading submission…</p>
      </section>
    );
  if (error) {
    const kind = error instanceof ApiError ? error.kind : 'unknown';
    const message =
      kind === 'not_found'
        ? 'Submission not found or no longer accessible.'
        : kind === 'forbidden'
          ? 'You do not have permission to view this submission.'
          : errorMessage(error);
    return (
      <section className="space-y-4">
        {navigation}
        <h1 className="text-2xl font-bold">Submission unavailable</h1>
        <p role="alert">{message}</p>
        {kind !== 'not_found' && kind !== 'forbidden' && (
          <button className="rounded border p-2" onClick={() => void load()}>
            Retry
          </button>
        )}
      </section>
    );
  }
  if (!detail) return null;
  const scores = new Map(
    (detail.scores ?? []).map((score) => [score.criterion_key, score]),
  );
  const submittedAt = new Date(detail.submitted_at);
  return (
    <section className="max-w-3xl space-y-5">
      {navigation}
      <h1 className="text-2xl font-bold">{detail.neutral_label}</h1>
      <p role="status">
        Submitted ·{' '}
        {Number.isNaN(submittedAt.getTime()) ? (
          'Time unavailable'
        ) : (
          <time dateTime={detail.submitted_at}>
            {submittedAt.toLocaleString()}
          </time>
        )}
      </p>
      <p>
        {detail.rubric.name} · version {detail.rubric.version}
      </p>
      <p className="text-sm">
        Structured model and provider details are hidden. Prompt and response
        text may identify a model.
      </p>
      <article className="panel space-y-3 p-4">
        <h2 className="text-lg font-bold">Response context</h2>
        <h3 className="font-bold">Prompt</h3>
        <pre className="whitespace-pre-wrap break-words">
          {detail.prompt ?? 'Unavailable'}
        </pre>
        {detail.context && (
          <>
            <h3 className="font-bold">Context</h3>
            <pre className="whitespace-pre-wrap break-words">
              {detail.context}
            </pre>
          </>
        )}
        <h3 className="font-bold">Response</h3>
        <pre className="whitespace-pre-wrap break-words">
          {detail.response_text ?? 'Unavailable'}
        </pre>
      </article>
      <article className="panel space-y-3 p-4">
        <h2 className="text-lg font-bold">Submitted scores</h2>
        {!detail.scores ? (
          <p>Submitted scores unavailable.</p>
        ) : detail.criteria?.length ? (
          <dl className="space-y-4">
            {detail.criteria.map((criterion) => {
              const score = scores.get(criterion.key);
              return (
                <div key={criterion.key}>
                  <dt className="font-semibold">{criterion.label}</dt>
                  <dd>
                    {score
                      ? scoreLabel(score, criterion)
                      : 'No score submitted'}
                  </dd>
                  {score?.rationale && (
                    <dd className="mt-1 whitespace-pre-wrap break-words text-sm">
                      Rationale: {score.rationale}
                    </dd>
                  )}
                </div>
              );
            })}
          </dl>
        ) : (
          <p>Rubric criteria unavailable.</p>
        )}
      </article>
      <article className="panel p-4">
        <h2 className="text-lg font-bold">Submitted feedback</h2>
        <p className="mt-2 whitespace-pre-wrap break-words">
          {detail.feedback === undefined
            ? 'Submitted feedback unavailable.'
            : detail.feedback || 'No feedback submitted.'}
        </p>
      </article>
    </section>
  );
}
