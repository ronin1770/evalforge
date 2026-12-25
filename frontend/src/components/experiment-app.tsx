'use client';

import Link from 'next/link';
import { ExperimentActions } from '@/components/experiment-actions';
import { ExperimentRuns } from '@/components/experiment-runs';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useState } from 'react';
import { errorMessage, type ApiError } from '@/lib/api';
import { datasetRequest, type Dataset } from '@/lib/dataset-api';
import {
  allConfigurations,
  experimentRequest,
  type Experiment,
  type ProviderConfiguration,
  type ExperimentRun,
} from '@/lib/experiment-api';

const LIMIT = 25;
const input =
  'block w-full rounded border border-[var(--border)] bg-[var(--panel)] p-2';
const button =
  'rounded border border-[var(--border)] px-3 py-2 disabled:opacity-50';

async function activeDatasets(tenantId: string): Promise<Dataset[]> {
  const items: Dataset[] = [];
  for (let offset = 0; ; offset += 100) {
    const page = await datasetRequest<Dataset[]>(
      tenantId,
      `?status=active&limit=100&offset=${offset}`,
    );
    items.push(...page);
    if (page.length < 100) return items;
  }
}

function message(cause: unknown): string {
  const error = cause as ApiError;
  if (
    error?.code === 'provider_configuration_ineligible' ||
    error?.code === 'provider_configuration_not_found'
  )
    return 'A selected provider configuration is no longer available. Reload the options and try again.';
  if (error?.code === 'provider_environment_unavailable')
    return 'A selected provider is unavailable. Try another configuration.';
  return errorMessage(cause);
}

export function ExperimentApp({
  tenantId,
  parts,
  canManage = true,
}: {
  tenantId: string;
  parts: string[];
  canManage?: boolean;
}) {
  const router = useRouter();
  const id = parts[0];
  const base = `/t/${encodeURIComponent(tenantId)}/experiments`;
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [experiment, setExperiment] = useState<Experiment | null>(null);
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [configurations, setConfigurations] = useState<ProviderConfiguration[]>(
    [],
  );
  const [offset, setOffset] = useState(0);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [datasetId, setDatasetId] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [validation, setValidation] = useState('');
  const [notice, setNotice] = useState('');
  const [currentRun, setCurrentRun] = useState<ExperimentRun | null>(null);
  const onRunState = useCallback(
    (value: ExperimentRun) => setCurrentRun(value),
    [],
  );

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      setExperiments(
        await experimentRequest<Experiment[]>(
          tenantId,
          'experiments',
          `?limit=${LIMIT}&offset=${offset}`,
        ),
      );
      setError('');
    } catch (cause) {
      setError(message(cause));
    } finally {
      setLoading(false);
    }
  }, [tenantId, offset]);

  const loadDetail = useCallback(async () => {
    if (!id || id === 'new') return;
    setLoading(true);
    try {
      setExperiment(
        await experimentRequest<Experiment>(
          tenantId,
          'experiments',
          `/${encodeURIComponent(id)}`,
        ),
      );
      setError('');
    } catch (cause) {
      setError(message(cause));
    } finally {
      setLoading(false);
    }
  }, [tenantId, id]);

  const loadOptions = useCallback(async () => {
    setLoading(true);
    try {
      const [datasetList, configurationList] = await Promise.all([
        activeDatasets(tenantId),
        allConfigurations(tenantId),
      ]);
      setDatasets(datasetList);
      setConfigurations(configurationList);
      setSelected((current) =>
        current.filter((id) =>
          configurationList.some((item) => item.id === id),
        ),
      );
    } catch (cause) {
      setError(message(cause));
    } finally {
      setLoading(false);
    }
  }, [tenantId]);

  useEffect(() => {
    queueMicrotask(() => {
      if (!id) void loadList();
      else if (id === 'new') void loadOptions();
      else void loadDetail();
    });
  }, [id, loadList, loadDetail, loadOptions]);

  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim() || !datasetId || selected.length === 0) {
      setValidation(
        'Enter a name, choose a dataset, and select at least one provider configuration.',
      );
      return;
    }
    setValidation('');
    setError('');
    setBusy(true);
    try {
      await experimentRequest<Experiment>(tenantId, 'experiments', '', {
        name: name.trim(),
        description: description.trim() || null,
        dataset_id: datasetId,
        provider_configuration_ids: selected,
      });
      setNotice('Experiment created.');
      setName('');
      setDescription('');
      setDatasetId('');
      setSelected([]);
      setOffset(0);
      await loadList();
      router.push(base);
    } catch (cause) {
      setError(message(cause));
      if (
        [
          'provider_configuration_ineligible',
          'provider_configuration_not_found',
        ].includes((cause as ApiError)?.code ?? '')
      )
        void loadOptions();
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-5">
      {id && (
        <Link className="underline" href={base}>
          Back to experiments
        </Link>
      )}
      {loading && <p role="status">Loading experiments…</p>}
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {!id && !loading && (
        <>
          {canManage && (
            <Link className={button} href={`${base}/new`}>
              Create Experiment
            </Link>
          )}
          {experiments.length === 0 && !error ? (
            <p>No experiments yet.</p>
          ) : (
            <ul className="space-y-3">
              {experiments.map((item) => (
                <li key={item.id} className="panel p-4">
                  <Link
                    className="font-semibold underline"
                    href={`${base}/${item.id}`}
                  >
                    {item.name}
                  </Link>
                  <p>
                    Dataset: {item.dataset_name} · Status: {item.status} ·
                    Created: {new Date(item.created_at).toLocaleDateString()}
                  </p>
                  <p>
                    Models:{' '}
                    {item.models
                      .map((model) => `${model.provider} ${model.model_name}`)
                      .join(', ') || 'None'}
                  </p>
                </li>
              ))}
            </ul>
          )}
          <div className="flex gap-3">
            <button
              className={button}
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - LIMIT))}
            >
              Previous
            </button>
            <button
              className={button}
              disabled={experiments.length < LIMIT}
              onClick={() => setOffset(offset + LIMIT)}
            >
              Next
            </button>
          </div>
        </>
      )}
      {id === 'new' && !loading && (
        <form onSubmit={create} className="max-w-xl space-y-4">
          <label className="block">
            Name{' '}
            <input
              className={input}
              maxLength={255}
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <label className="block">
            Description{' '}
            <textarea
              className={input}
              maxLength={2000}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </label>
          <label className="block">
            Dataset{' '}
            <select
              className={input}
              required
              value={datasetId}
              onChange={(e) => setDatasetId(e.target.value)}
            >
              <option value="">Select a dataset</option>
              {datasets.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          {datasets.length === 0 && <p>No active datasets are available.</p>}
          <fieldset className="space-y-2">
            <legend className="font-semibold">Provider configurations</legend>
            {configurations.length === 0 && (
              <p>
                No active provider configurations with models are available.
              </p>
            )}
            {configurations.map((item) => (
              <label key={item.id} className="flex gap-2">
                <input
                  type="checkbox"
                  checked={selected.includes(item.id)}
                  onChange={(e) =>
                    setSelected((current) =>
                      e.target.checked
                        ? [...current, item.id]
                        : current.filter((id) => id !== item.id),
                    )
                  }
                />
                {item.provider} · {item.name} · {item.model}
              </label>
            ))}
          </fieldset>
          {validation && <p role="alert">{validation}</p>}
          <button
            className={button}
            disabled={
              busy || datasets.length === 0 || configurations.length === 0
            }
          >
            Create
          </button>
        </form>
      )}
      {id && id !== 'new' && !loading && experiment && (
        <article className="panel space-y-2 p-4">
          <h2 className="text-xl font-semibold">{experiment.name}</h2>
          <p>{experiment.description}</p>
          <p>Dataset: {experiment.dataset_name}</p>
          <p>Status: {experiment.status}</p>
          <p>Created: {new Date(experiment.created_at).toLocaleString()}</p>
          <p>Updated: {new Date(experiment.updated_at).toLocaleString()}</p>
          <h3 className="font-semibold">Selected models</h3>
          <ul>
            {experiment.models.map((model) => (
              <li key={model.id}>
                {model.provider} · {model.configuration_name} ·{' '}
                {model.model_name}
              </li>
            ))}
          </ul>
          {canManage && (
            <ExperimentActions
              tenantId={tenantId}
              experiment={experiment}
              onActivated={() => void loadDetail()}
              currentRun={currentRun}
              onRunCreated={(created) => {
                setCurrentRun(created);
                router.push(`${base}/${experiment.id}/runs/${created.id}`);
              }}
            />
          )}
          <ExperimentRuns
            tenantId={tenantId}
            experiment={experiment}
            selectedId={parts[1] === 'runs' ? parts[2] : undefined}
            onRunState={onRunState}
          />
        </article>
      )}
    </section>
  );
}
