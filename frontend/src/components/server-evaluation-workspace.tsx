'use client';

import { useEffect, useRef, useState } from 'react';
import { evaluationRequest, jsonRequest } from '@/lib/evaluation-api';
import { ApiError, errorMessage } from '@/lib/api';

type Criterion = {
  key: string;
  label: string;
  kind: 'numeric' | 'pass_fail' | 'labeled';
  scale?: { min: number; max: number; step: number };
  options?: { id: string; label: string; value: number }[];
  guidance?: string;
  allow_na?: boolean;
  allow_unable?: boolean;
  require_rationale?: boolean;
};
type Detail = {
  task_id: string;
  neutral_label: string;
  status: string;
  prompt: string;
  context: string | null;
  response_text: string;
  criteria: Criterion[];
  revision: number;
  draft?: {
    criteria: {
      criterion_key: string;
      value: string | number | null;
      selected_option_id?: string;
      rationale?: string;
    }[];
    feedback?: string;
    revision: number;
  };
};

export function ServerEvaluationWorkspace({
  tenantId,
  taskId,
}: {
  tenantId: string;
  taskId: string;
}) {
  const [detail, setDetail] = useState<Detail | null>(null);
  const [scores, setScores] = useState<Record<string, string>>({});
  const [feedback, setFeedback] = useState('');
  const [rationales, setRationales] = useState<Record<string, string>>({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const replayKey = useRef(crypto.randomUUID());
  const [conflict, setConflict] = useState(false);
  async function reload() {
    try {
      const data = await evaluationRequest<Detail>(
        tenantId,
        `evaluation-queue/tasks/${encodeURIComponent(taskId)}`,
      );
      setDetail(data);
      setScores(
        Object.fromEntries(
          (data.draft?.criteria ?? []).map((score) => [
            score.criterion_key,
            String(score.selected_option_id ?? score.value ?? ''),
          ]),
        ),
      );
      setRationales(
        Object.fromEntries(
          (data.draft?.criteria ?? []).map((score) => [
            score.criterion_key,
            score.rationale ?? '',
          ]),
        ),
      );
      setFeedback(data.draft?.feedback ?? '');
      replayKey.current = crypto.randomUUID();
      setConflict(false);
      setError('');
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }
  useEffect(() => {
    void evaluationRequest<Detail>(
      tenantId,
      `evaluation-queue/tasks/${encodeURIComponent(taskId)}`,
    )
      .then((data) => {
        setDetail(data);
        setScores(
          Object.fromEntries(
            (data.draft?.criteria ?? []).map((score) => [
              score.criterion_key,
              String(score.selected_option_id ?? score.value ?? ''),
            ]),
          ),
        );
        setRationales(
          Object.fromEntries(
            (data.draft?.criteria ?? []).map((score) => [
              score.criterion_key,
              score.rationale ?? '',
            ]),
          ),
        );
        setFeedback(data.draft?.feedback ?? '');
      })
      .catch((cause) => setError(errorMessage(cause)));
  }, [tenantId, taskId]);

  function scorePayload(includeEmpty: boolean) {
    return detail!.criteria
      .filter((criterion) => includeEmpty || scores[criterion.key])
      .map((criterion) => {
        const value = scores[criterion.key];
        const rationale = rationales[criterion.key] ?? null;
        if (value === 'not_applicable' || value === 'unable_to_verify')
          return { criterion_key: criterion.key, value, rationale };
        if (criterion.kind === 'numeric')
          return {
            criterion_key: criterion.key,
            value: Number(value),
            rationale,
          };
        if (criterion.kind === 'labeled')
          return {
            criterion_key: criterion.key,
            value: null,
            selected_option_id: value,
            rationale,
          };
        return { criterion_key: criterion.key, value, rationale };
      });
  }

  async function saveDraft() {
    if (!detail) return;
    setBusy(true);
    try {
      const saved = await evaluationRequest<{ revision: number }>(
        tenantId,
        `evaluation-queue/tasks/${encodeURIComponent(taskId)}/draft`,
        jsonRequest('PUT', {
          criteria: scorePayload(false),
          feedback,
          expected_draft_revision: detail.draft?.revision ?? 0,
        }),
      );
      setDetail({
        ...detail,
        status: 'in_progress',
        draft: { criteria: [], feedback, revision: saved.revision },
      });
      setError('');
    } catch (cause) {
      setConflict(cause instanceof ApiError && cause.kind === 'conflict');
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  async function submit() {
    if (!detail) return;
    setBusy(true);
    try {
      await evaluationRequest(
        tenantId,
        `evaluation-queue/tasks/${encodeURIComponent(taskId)}/submissions`,
        jsonRequest(
          'POST',
          {
            criteria: scorePayload(true),
            feedback,
            expected_draft_revision: detail.draft?.revision ?? 0,
            expected_task_revision: detail.revision,
          },
          replayKey.current,
        ),
      );
      setDetail({ ...detail, status: 'submitted' });
      setError('');
    } catch (cause) {
      setConflict(cause instanceof ApiError && cause.kind === 'conflict');
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  if (error && !detail)
    return (
      <p role="alert">
        {error} <button onClick={() => void reload()}>Retry</button>
      </p>
    );
  if (!detail) return <p role="status">Loading evaluation…</p>;
  return (
    <section className="max-w-3xl space-y-5">
      <h1 className="text-2xl font-bold">{detail.neutral_label}</h1>
      <p className="text-sm">
        Structured model and provider details are hidden. Prompt and response
        text may identify a model.
      </p>
      <article className="panel p-4">
        <h2 className="font-bold">Prompt</h2>
        <pre className="whitespace-pre-wrap">{detail.prompt}</pre>
        {detail.context && (
          <>
            <h3 className="mt-3 font-bold">Context</h3>
            <pre className="whitespace-pre-wrap">{detail.context}</pre>
          </>
        )}
      </article>
      <article className="panel p-4">
        <h2 className="font-bold">Response</h2>
        <pre className="whitespace-pre-wrap">{detail.response_text}</pre>
      </article>
      {detail.status === 'submitted' ? (
        <p role="status">Evaluation submitted.</p>
      ) : (
        <div className="panel space-y-4 p-4">
          {detail.criteria.map((criterion) => (
            <label className="block" key={criterion.key}>
              <strong>{criterion.label}</strong>
              {criterion.guidance && <p>{criterion.guidance}</p>}
              <select
                className="mt-1 block w-full rounded border p-2"
                value={scores[criterion.key] ?? ''}
                onChange={(event) =>
                  setScores({ ...scores, [criterion.key]: event.target.value })
                }
              >
                <option value="">Select a score</option>
                {criterion.kind === 'numeric' &&
                  criterion.scale &&
                  Array.from(
                    {
                      length:
                        Math.floor(
                          (criterion.scale.max - criterion.scale.min) /
                            criterion.scale.step,
                        ) + 1,
                    },
                    (_, i) => criterion.scale!.min + i * criterion.scale!.step,
                  ).map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                {criterion.kind === 'pass_fail' && (
                  <>
                    <option value="pass">Pass</option>
                    <option value="fail">Fail</option>
                  </>
                )}
                {criterion.kind === 'labeled' &&
                  criterion.options?.map((option) => (
                    <option key={option.id} value={option.id}>
                      {option.label}
                    </option>
                  ))}
                {criterion.allow_na && (
                  <option value="not_applicable">Not applicable</option>
                )}
                {criterion.allow_unable && (
                  <option value="unable_to_verify">Unable to verify</option>
                )}
              </select>
              {criterion.require_rationale && (
                <textarea
                  className="mt-2 block w-full rounded border p-2"
                  aria-label={`${criterion.label} rationale`}
                  value={rationales[criterion.key] ?? ''}
                  onChange={(event) =>
                    setRationales({
                      ...rationales,
                      [criterion.key]: event.target.value,
                    })
                  }
                />
              )}
            </label>
          ))}
          <label className="block">
            Feedback
            <textarea
              className="mt-1 block w-full rounded border p-2"
              value={feedback}
              onChange={(event) => setFeedback(event.target.value)}
            />
          </label>
          {error && (
            <p role="alert">
              {error}
              {conflict ? (
                <>
                  {' '}
                  Your unsaved edits are still here. Reloading will replace them
                  with the server version.{' '}
                  <button className="underline" onClick={() => void reload()}>
                    Reload server version
                  </button>
                </>
              ) : (
                <>
                  {' '}
                  <button className="underline" onClick={() => void reload()}>
                    Check server state
                  </button>
                </>
              )}
            </p>
          )}
          <button
            className="mr-2 rounded border p-2"
            disabled={busy}
            onClick={saveDraft}
          >
            Save draft
          </button>
          <button
            className="rounded border p-2"
            disabled={
              busy ||
              detail.criteria.some(
                (criterion) =>
                  !scores[criterion.key] ||
                  (criterion.require_rationale &&
                    !rationales[criterion.key]?.trim()),
              )
            }
            onClick={submit}
          >
            Submit evaluation
          </button>
        </div>
      )}
    </section>
  );
}
