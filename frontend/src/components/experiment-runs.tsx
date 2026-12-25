'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage } from '@/lib/api';
import {
  experimentRequest,
  type CombinationPage,
  type Experiment,
  type ExperimentRun,
  type RunPage,
  type RunCombination,
  type RunSummary,
} from '@/lib/experiment-api';

const button =
  'rounded border border-[var(--border)] px-3 py-2 disabled:opacity-50';
const PAGE = 25;
const terminal = (status: ExperimentRun['status']) =>
  status === 'completed' || status === 'failed' || status === 'cancelled';
const date = (value?: string | null) =>
  value ? new Date(value).toLocaleString() : '—';
const duration = (run: ExperimentRun) =>
  run.started_at
    ? `${Math.max(0, Math.round((new Date(run.completed_at ?? Date.now()).getTime() - new Date(run.started_at).getTime()) / 1000))} s`
    : '—';

export function ExperimentRuns({
  tenantId,
  experiment,
  selectedId,
  onRunState,
}: {
  tenantId: string;
  experiment: Experiment;
  selectedId?: string;
  onRunState?: (run: ExperimentRun) => void;
}) {
  const base = `/t/${encodeURIComponent(tenantId)}/experiments/${encodeURIComponent(experiment.id)}/runs`;
  const path = `/${encodeURIComponent(experiment.id)}/runs`;
  const [runs, setRuns] = useState<ExperimentRun[]>([]);
  const [runTotal, setRunTotal] = useState(0);
  const [runOffset, setRunOffset] = useState(0);
  const [run, setRun] = useState<ExperimentRun | null>(null);
  const [tab, setTab] = useState<'Overview' | 'Results' | 'Errors'>('Overview');
  const [model, setModel] = useState('');
  const [status, setStatus] = useState('');
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<CombinationPage | null>(null);
  const [summary, setSummary] = useState<RunSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [pageError, setPageError] = useState('');
  const listSequence = useRef(0);
  const detailSequence = useRef(0);
  const pageSequence = useRef(0);
  const polling = useRef(false);

  const loadRuns = useCallback(async () => {
    const sequence = ++listSequence.current;
    setLoading(true);
    try {
      const page = await experimentRequest<RunPage>(
        tenantId,
        'experiments',
        `${path}/history?limit=${PAGE}&offset=${runOffset}`,
      );
      if (sequence === listSequence.current) {
        setRuns(page.items);
        setRunTotal(page.total);
        setError('');
      }
    } catch (cause) {
      if (sequence === listSequence.current) setError(errorMessage(cause));
    } finally {
      if (sequence === listSequence.current) setLoading(false);
    }
  }, [tenantId, path, runOffset]);

  const loadRun = useCallback(async () => {
    if (!selectedId) return;
    const sequence = ++detailSequence.current;
    try {
      const value = await experimentRequest<ExperimentRun>(
        tenantId,
        'experiments',
        `${path}/${encodeURIComponent(selectedId)}`,
      );
      if (sequence === detailSequence.current) {
        setRun(value);
        setError('');
        onRunState?.(value);
      }
    } catch (cause) {
      if (sequence === detailSequence.current) setError(errorMessage(cause));
    }
  }, [tenantId, path, selectedId, onRunState]);

  const loadPage = useCallback(async () => {
    if (!selectedId || tab === 'Overview') return;
    const sequence = ++pageSequence.current;
    const filters = new URLSearchParams({
      limit: String(PAGE),
      offset: String(offset),
    });
    if (model) filters.set('experiment_model_id', model);
    if (tab === 'Errors') filters.set('status', 'failed');
    else if (status) filters.set('status', status);
    try {
      const value = await experimentRequest<CombinationPage>(
        tenantId,
        'experiments',
        `${path}/${encodeURIComponent(selectedId)}/combinations?${filters}`,
      );
      if (sequence === pageSequence.current) {
        setPage(value);
        setPageError('');
      }
    } catch (cause) {
      if (sequence === pageSequence.current) setPageError(errorMessage(cause));
    }
  }, [tenantId, path, selectedId, tab, model, status, offset]);

  useEffect(() => {
    const sequence = listSequence;
    queueMicrotask(() => {
      void loadRuns();
    });
    return () => {
      sequence.current++;
    };
  }, [loadRuns]);
  useEffect(() => {
    const sequence = detailSequence;
    queueMicrotask(() => {
      void loadRun();
    });
    return () => {
      sequence.current++;
    };
  }, [loadRun]);
  useEffect(() => {
    const sequence = pageSequence;
    queueMicrotask(() => {
      void loadPage();
    });
    return () => {
      sequence.current++;
    };
  }, [loadPage]);
  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    void experimentRequest<RunSummary>(
      tenantId,
      'experiments',
      `${path}/${encodeURIComponent(selectedId)}/summary`,
    )
      .then((value) => {
        if (active) setSummary(value);
      })
      .catch((cause) => {
        if (active) setError(errorMessage(cause));
      });
    return () => {
      active = false;
      setSummary(null);
    };
  }, [tenantId, path, selectedId]);

  const runStatus = run?.status;
  useEffect(() => {
    if (!selectedId || !runStatus || terminal(runStatus)) return;
    const timer = window.setInterval(() => {
      if (document.hidden || polling.current) return;
      polling.current = true;
      void Promise.all([loadRun(), loadPage(), loadRuns()]).finally(() => {
        polling.current = false;
      });
    }, 3000);
    const visible = () => {
      if (!document.hidden && !polling.current) {
        polling.current = true;
        void Promise.all([loadRun(), loadPage(), loadRuns()]).finally(() => {
          polling.current = false;
        });
      }
    };
    document.addEventListener('visibilitychange', visible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', visible);
    };
  }, [selectedId, runStatus, loadRun, loadPage, loadRuns]);

  const refresh = () => {
    if (selectedId) void Promise.all([loadRun(), loadPage(), loadRuns()]);
    else void loadRuns();
  };
  const changeTab = (value: typeof tab) => {
    setTab(value);
    setOffset(0);
    setPage(null);
  };
  const progress =
    run && run.total_combinations
      ? Math.round(
          ((run.completed_combinations ?? 0) * 100) / run.total_combinations,
        )
      : 0;
  const rows = page?.items ?? [];
  const renderRow = (item: RunCombination) => (
    <li
      key={`${item.experiment_run_item_id}:${item.experiment_run_model_id}`}
      className="panel space-y-1 p-4"
    >
      <p className="font-semibold">
        Item {item.ordinal + 1} · {item.dataset_item_id}
      </p>
      <p className="whitespace-pre-wrap">Prompt: {item.prompt}</p>
      {item.context && (
        <p className="whitespace-pre-wrap">Context: {item.context}</p>
      )}
      {item.reference_response && (
        <p className="whitespace-pre-wrap">
          Reference: {item.reference_response}
        </p>
      )}
      <p>
        {item.provider_name} · {item.model_name} · {item.status}
      </p>
      {item.response_text !== null && (
        <p className="whitespace-pre-wrap">Response: {item.response_text}</p>
      )}
      {item.response_text === null && item.status !== 'failed' && (
        <p>Response pending</p>
      )}
      {(item.input_tokens !== null ||
        item.output_tokens !== null ||
        item.total_tokens !== null) && (
        <p>
          Tokens: input {item.input_tokens ?? '—'}, output{' '}
          {item.output_tokens ?? '—'}, total {item.total_tokens ?? '—'}
        </p>
      )}
      {item.status === 'failed' && (
        <p role="alert">
          {item.error_code ?? 'execution_error'}:{' '}
          {item.error_message ?? 'Execution failed.'} · Attempts:{' '}
          {item.attempt_count}
        </p>
      )}
    </li>
  );

  return (
    <section className="space-y-4" aria-label="Experiment runs">
      <div className="flex items-center gap-3">
        <h3 className="text-lg font-semibold">Runs</h3>
        <button className={button} onClick={refresh}>
          Refresh
        </button>
      </div>
      {loading && <p role="status">Loading runs…</p>}
      {error && <p role="alert">{error}</p>}
      {!loading && runs.length === 0 && !error && <p>No runs yet.</p>}
      {!loading && <p>{runTotal} runs</p>}
      <ul className="space-y-2">
        {runs.map((value) => (
          <li key={value.id}>
            <Link className="underline" href={`${base}/${value.id}`}>
              {value.id}
            </Link>{' '}
            · {value.status} · Created {date(value.created_at)} · Started{' '}
            {date(value.started_at)} · Completed {date(value.completed_at)} ·{' '}
            {value.completed_combinations ?? 0}/{value.total_combinations ?? 0}{' '}
            complete · {value.failed_combinations ?? 0} failed ·{' '}
            {value.total_combinations
              ? Math.round(
                  ((value.completed_combinations ?? 0) * 100) /
                    value.total_combinations,
                )
              : 0}
            % · {duration(value)}
          </li>
        ))}
      </ul>
      <div className="flex gap-2">
        <button
          className={button}
          disabled={runOffset === 0}
          onClick={() => setRunOffset(Math.max(0, runOffset - PAGE))}
        >
          Previous runs
        </button>
        <button
          className={button}
          disabled={runOffset + PAGE >= runTotal}
          onClick={() => setRunOffset(runOffset + PAGE)}
        >
          Next runs
        </button>
      </div>
      {selectedId && run && (
        <div className="space-y-4 border-t border-[var(--border)] pt-4">
          <h4 className="font-semibold">Run {run.id}</h4>
          <div className="flex gap-2" role="tablist">
            {(['Overview', 'Results', 'Errors'] as const).map((value) => (
              <button
                key={value}
                role="tab"
                aria-selected={tab === value}
                className={button}
                onClick={() => changeTab(value)}
              >
                {value}
              </button>
            ))}
          </div>
          {tab === 'Overview' && (
            <div role="tabpanel" className="space-y-2">
              <p>
                Experiment: {experiment.name} · Dataset:{' '}
                {experiment.dataset_name}
              </p>
              <p>
                Run status: {run.status} · Dataset items:{' '}
                {summary?.dataset_item_count ?? '—'}
              </p>
              <p>
                Expected: {run.total_combinations ?? 0} · Completed:{' '}
                {run.completed_combinations ?? 0} · Successful:{' '}
                {run.successful_combinations ?? 0} · Failed:{' '}
                {run.failed_combinations ?? 0}
              </p>
              <p>Progress: {progress}%</p>
              <progress
                value={progress}
                max={100}
                aria-label="Execution progress"
              />
              <p>
                Created: {date(run.created_at)} · Started:{' '}
                {date(run.started_at)} · Completed: {date(run.completed_at)} ·
                Duration: {duration(run)}
              </p>
              <p>
                Models:{' '}
                {summary?.models
                  .map((item) => `${item.provider_name} ${item.model_name}`)
                  .join(', ') ?? '—'}
              </p>
              {summary?.total_tokens != null && (
                <p>
                  Tokens: input {summary.input_tokens ?? '—'}, output{' '}
                  {summary.output_tokens ?? '—'}, total {summary.total_tokens}
                </p>
              )}
              {run.failure_summary && <p role="alert">{run.failure_summary}</p>}
            </div>
          )}
          {tab !== 'Overview' && (
            <div role="tabpanel" className="space-y-3">
              {tab === 'Errors' && run.failure_summary && (
                <p role="alert">Run failure: {run.failure_summary}</p>
              )}
              <div className="flex gap-2">
                <label>
                  Model{' '}
                  <select
                    value={model}
                    onChange={(event) => {
                      setModel(event.target.value);
                      setOffset(0);
                    }}
                  >
                    <option value="">All models</option>
                    {summary?.models.map((item) => (
                      <option
                        key={item.experiment_model_id}
                        value={item.experiment_model_id}
                      >
                        {item.provider_name} {item.model_name}
                      </option>
                    ))}
                  </select>
                </label>
                {tab === 'Results' && (
                  <label>
                    Status{' '}
                    <select
                      value={status}
                      onChange={(event) => {
                        setStatus(event.target.value);
                        setOffset(0);
                      }}
                    >
                      <option value="">All statuses</option>
                      {(
                        ['pending', 'running', 'completed', 'failed'] as const
                      ).map((value) => (
                        <option key={value} value={value}>
                          {value}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
              {pageError && <p role="alert">{pageError}</p>}
              {!page && !pageError && (
                <p role="status">Loading combinations…</p>
              )}
              {page && (
                <>
                  <p>{page.total} combinations</p>
                  {rows.length === 0 && (
                    <p>No {tab.toLowerCase()} on this page.</p>
                  )}
                  <ul className="space-y-3">{rows.map(renderRow)}</ul>
                  <div className="flex gap-2">
                    <button
                      className={button}
                      disabled={offset === 0}
                      onClick={() => setOffset(Math.max(0, offset - PAGE))}
                    >
                      Previous
                    </button>
                    <button
                      className={button}
                      disabled={offset + PAGE >= page.total}
                      onClick={() => setOffset(offset + PAGE)}
                    >
                      Next
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
