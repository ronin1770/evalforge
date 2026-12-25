'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, errorMessage } from '@/lib/api';
import {
  experimentRequest,
  type Experiment,
  type ExperimentRun,
} from '@/lib/experiment-api';

const button =
  'rounded border border-[var(--border)] px-3 py-2 disabled:opacity-50';
const active = (run: ExperimentRun | null) =>
  run?.status === 'pending' || run?.status === 'running';

export function ExperimentActions({
  tenantId,
  experiment,
  onActivated,
  onRunCreated,
  currentRun,
}: {
  tenantId: string;
  experiment: Experiment;
  onActivated: () => void;
  onRunCreated?: (run: ExperimentRun) => void;
  currentRun?: ExperimentRun | null;
}) {
  const [run, setRun] = useState<ExperimentRun | null>(null);
  const [checking, setChecking] = useState(true);
  const [statusKnown, setStatusKnown] = useState(false);
  const [busy, setBusy] = useState(false);
  const [activated, setActivated] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [error, setError] = useState('');
  const guard = useRef(false);
  const latestId = useRef<string | null>(null);
  const path = `/${encodeURIComponent(experiment.id)}/runs`;

  const refresh = useCallback(async () => {
    setChecking(true);
    try {
      let latest: ExperimentRun | null = null;
      let running: ExperimentRun | undefined;
      for (let offset = 0; ; offset += 100) {
        const rows = await experimentRequest<ExperimentRun[]>(
          tenantId,
          'experiments',
          `${path}?limit=100&offset=${offset}`,
        );
        if (offset === 0) latest = rows[0] ?? null;
        running = rows.find((item) => active(item));
        if (running || rows.length < 100) break;
      }
      if (latest && latest.id !== latestId.current) setUncertain(false);
      latestId.current = latest?.id ?? null;
      setRun(running ?? latest);
      setStatusKnown(true);
      return running ?? latest;
    } finally {
      setChecking(false);
    }
  }, [tenantId, path]);

  useEffect(() => {
    queueMicrotask(() => {
      void refresh().catch(() =>
        setError('Run status is unavailable. Reload to check before running.'),
      );
    });
  }, [refresh]);

  useEffect(() => {
    if (currentRun)
      queueMicrotask(() =>
        setRun((existing) =>
          active(existing) && existing?.id !== currentRun.id
            ? existing
            : currentRun,
        ),
      );
  }, [currentRun]);

  useEffect(() => {
    // Standalone callers retain status monitoring; the Runs UI owns polling when present.
    if (onRunCreated || !active(run)) return;
    let pending = false;
    const timer = window.setInterval(() => {
      if (document.hidden || pending) return;
      pending = true;
      void experimentRequest<ExperimentRun>(
        tenantId,
        'experiments',
        `${path}/${encodeURIComponent(run!.id)}`,
      )
        .then(setRun)
        .catch(() =>
          setError(
            'Run status is unavailable. Reload to check before running.',
          ),
        )
        .finally(() => {
          pending = false;
        });
    }, 3000);
    return () => window.clearInterval(timer);
  }, [tenantId, path, run, onRunCreated]);

  async function activate() {
    if (guard.current || experiment.status !== 'draft' || activated) return;
    guard.current = true;
    setBusy(true);
    setError('');
    try {
      await experimentRequest<Experiment>(
        tenantId,
        'experiments',
        `/${encodeURIComponent(experiment.id)}`,
        { status: 'active' },
        'PATCH',
      );
      setActivated(true);
      onActivated();
    } catch (cause) {
      setError(errorMessage(cause));
      if (
        cause instanceof ApiError &&
        (cause.kind === 'network' || cause.kind === 'server')
      ) {
        try {
          const current = await experimentRequest<Experiment>(
            tenantId,
            'experiments',
            `/${encodeURIComponent(experiment.id)}`,
          );
          if (current.status === 'active') {
            setActivated(true);
            setError('');
            onActivated();
          }
        } catch {
          setActivated(true);
          setError(
            'Activation outcome is unknown. Reload the experiment before trying again.',
          );
        }
      }
    } finally {
      guard.current = false;
      setBusy(false);
    }
  }

  async function trigger() {
    if (
      guard.current ||
      busy ||
      checking ||
      !statusKnown ||
      uncertain ||
      active(run) ||
      experiment.status !== 'active'
    )
      return;
    if (!window.confirm(`Run experiment "${experiment.name}"?`)) return;
    guard.current = true;
    setBusy(true);
    setError('');
    try {
      const created = await experimentRequest<ExperimentRun>(
        tenantId,
        'experiments',
        path,
        {},
      );
      latestId.current = created.id;
      setRun(created);
      onRunCreated?.(created);
    } catch (cause) {
      const ambiguous =
        cause instanceof ApiError &&
        (cause.kind === 'network' || cause.kind === 'server');
      if (ambiguous) setUncertain(true);
      setError(
        ambiguous
          ? 'The request outcome is unknown. Check the run status or reload before trying again.'
          : cause instanceof ApiError && cause.code === 'experiment_run_active'
            ? 'An execution is already pending or running.'
            : cause instanceof ApiError &&
                cause.code === 'experiment_run_too_soon'
              ? 'Wait five seconds between runs.'
              : errorMessage(cause),
      );
      try {
        await refresh();
      } catch {
        // Keep the action disabled until status can be checked.
        setUncertain(true);
      }
    } finally {
      guard.current = false;
      setBusy(false);
    }
  }

  return (
    <div className="mt-3 space-y-2">
      <div className="flex flex-wrap gap-2">
        <button
          className={button}
          disabled={busy || activated || experiment.status !== 'draft'}
          onClick={() => void activate()}
        >
          Activate
        </button>
        <button
          className={button}
          disabled={
            busy ||
            checking ||
            !statusKnown ||
            uncertain ||
            active(run) ||
            experiment.status !== 'active'
          }
          onClick={() => void trigger()}
        >
          Run Experiment
        </button>
        {busy && <span role="status">Working…</span>}
      </div>
      {run && (
        <p>
          Run: {run.id} · {run.status}
        </p>
      )}
      {error && <p role="alert">{error}</p>}
      {uncertain && (
        <button
          className="underline"
          onClick={() =>
            void refresh().catch(() =>
              setError(
                'Run status is unavailable. Reload to check before running.',
              ),
            )
          }
        >
          Check run status
        </button>
      )}
    </div>
  );
}
