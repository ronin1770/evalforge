'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage } from '@/lib/api';
import {
  DatasetApiError,
  datasetJson,
  datasetRequest,
  type Dataset,
  type DatasetItem,
  type ImportIssue,
  type ImportResult,
} from '@/lib/dataset-api';
import type { Role } from '@/lib/tenant';

const LIMIT = 25;
const input =
  'block w-full rounded border border-[var(--border)] bg-[var(--panel)] p-2';
const button =
  'rounded border border-[var(--border)] px-3 py-2 disabled:opacity-50';

function message(cause: unknown): string {
  if (cause instanceof DatasetApiError) {
    if (cause.status === 413)
      return 'File is too large for the server import limit.';
    if (cause.status === 415)
      return 'Use a CSV or JSON file in the supported format.';
    if (cause.status === 400)
      return 'The request was rejected. Check the entered values.';
  }
  if (
    cause instanceof DatasetApiError &&
    cause.serverMessage &&
    (cause.kind === 'conflict' || cause.kind === 'validation')
  )
    return cause.serverMessage;
  return errorMessage(cause);
}

function ImportErrors({
  issues,
  truncated,
}: {
  issues: ImportIssue[];
  truncated: boolean;
}) {
  if (!issues.length) return null;
  return (
    <div role="alert">
      <p>The whole file was rejected. No records were imported.</p>
      <ul className="list-disc pl-6">
        {issues.map((issue, index) => (
          <li key={index}>
            {issue.row ? `Row ${issue.row}: ` : ''}
            {issue.field ? `${issue.field}: ` : ''}
            {issue.message}
          </li>
        ))}
      </ul>
      {truncated && <p>Additional errors were omitted by the server.</p>}
    </div>
  );
}

export function DatasetApp({
  tenantId,
  role,
  parts,
}: {
  tenantId: string;
  role: Role;
  parts: string[];
}) {
  const router = useRouter();
  const manager = role === 'owner' || role === 'admin';
  const id = parts[0];
  const base = `/t/${encodeURIComponent(tenantId)}/datasets`;
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [items, setItems] = useState<DatasetItem[]>([]);
  const [offset, setOffset] = useState(0);
  const [itemOffset, setItemOffset] = useState(0);
  const [search, setSearch] = useState('');
  const [appliedSearch, setAppliedSearch] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [prompt, setPrompt] = useState('');
  const [context, setContext] = useState('');
  const [referenceResponse, setReferenceResponse] = useState('');
  const [editingItem, setEditingItem] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [importResult, setImportResult] = useState<ImportResult | null>(null);
  const [importIssues, setImportIssues] = useState<ImportIssue[]>([]);
  const [errorsTruncated, setErrorsTruncated] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const initializedId = useRef<string | null>(null);

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      const query = new URLSearchParams({
        limit: String(LIMIT),
        offset: String(offset),
      });
      if (appliedSearch) query.set('name', appliedSearch);
      setDatasets(await datasetRequest<Dataset[]>(tenantId, `?${query}`));
      setError('');
    } catch (cause) {
      setError(message(cause));
    } finally {
      setLoading(false);
    }
  }, [tenantId, offset, appliedSearch]);
  const loadDetail = useCallback(async () => {
    if (!id || id === 'new') return;
    setLoading(true);
    try {
      const [record, page] = await Promise.all([
        datasetRequest<Dataset>(tenantId, `/${encodeURIComponent(id)}`),
        datasetRequest<DatasetItem[]>(
          tenantId,
          `/${encodeURIComponent(id)}/items?limit=${LIMIT}&offset=${itemOffset}`,
        ),
      ]);
      setDataset(record);
      setItems(page);
      if (initializedId.current !== record.id) {
        setName(record.name);
        setDescription(record.description ?? '');
        initializedId.current = record.id;
      }
      setError('');
    } catch (cause) {
      setError(message(cause));
    } finally {
      setLoading(false);
    }
  }, [tenantId, id, itemOffset]);
  useEffect(() => {
    queueMicrotask(() => {
      if (!id) void loadList();
      else if (id === 'new') setLoading(false);
      else void loadDetail();
    });
  }, [id, loadList, loadDetail]);

  async function mutate(action: () => Promise<void>, success: string) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await action();
      setNotice(success);
    } catch (cause) {
      setError(message(cause));
    } finally {
      setBusy(false);
    }
  }
  async function createDataset() {
    await mutate(async () => {
      const created = await datasetRequest<Dataset>(
        tenantId,
        '',
        datasetJson('POST', { name, description }),
      );
      router.push(`${base}/${created.id}`);
    }, 'Dataset created.');
  }
  async function saveDataset() {
    if (!dataset) return;
    await mutate(async () => {
      const saved = await datasetRequest<Dataset>(
        tenantId,
        `/${dataset.id}`,
        datasetJson('PATCH', { name, description }),
      );
      setDataset(saved);
    }, 'Dataset saved.');
  }
  async function setArchive(action: 'archive' | 'restore') {
    if (
      !dataset ||
      !window.confirm(
        `${action === 'archive' ? 'Archive' : 'Restore'} ${dataset.name}?`,
      )
    )
      return;
    await mutate(
      async () => {
        const saved = await datasetRequest<Dataset>(
          tenantId,
          `/${dataset.id}/${action}`,
          datasetJson('POST', {}),
        );
        setDataset(saved);
      },
      `Dataset ${action === 'archive' ? 'archived' : 'restored'}.`,
    );
  }
  function editItem(item: DatasetItem) {
    setEditingItem(item.id);
    setPrompt(item.prompt);
    setContext(item.context ?? '');
    setReferenceResponse(item.reference_response ?? '');
    setError('');
  }
  function clearItem() {
    setEditingItem(null);
    setPrompt('');
    setContext('');
    setReferenceResponse('');
  }
  async function saveItem() {
    if (!dataset) return;
    await mutate(
      async () => {
        const values = {
          prompt,
          context: context || null,
          reference_response: referenceResponse || null,
        };
        await datasetRequest(
          tenantId,
          `/${dataset.id}/items${editingItem ? `/${editingItem}` : ''}`,
          datasetJson(editingItem ? 'PATCH' : 'POST', values),
        );
        clearItem();
        await loadDetail();
      },
      editingItem ? 'Item saved.' : 'Item added.',
    );
  }
  async function removeItem(item: DatasetItem) {
    if (
      !dataset ||
      !window.confirm(`Remove item ${item.ordinal + 1}? This cannot be undone.`)
    )
      return;
    await mutate(async () => {
      await datasetRequest<void>(
        tenantId,
        `/${dataset.id}/items/${item.id}`,
        { method: 'DELETE' },
        'void',
      );
      await loadDetail();
    }, 'Item removed.');
  }
  async function importFile() {
    if (!dataset || !file) return;
    setImportIssues([]);
    setImportResult(null);
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const form = new FormData();
      form.set('file', file);
      const result = await datasetRequest<ImportResult>(
        tenantId,
        `/${dataset.id}/import`,
        { method: 'POST', body: form },
      );
      setImportResult(result);
      setFile(null);
      setNotice(`${result.imported_records} records imported.`);
      await loadDetail();
      setItemOffset(0);
    } catch (cause) {
      if (cause instanceof DatasetApiError) {
        setImportIssues(cause.issues);
        setErrorsTruncated(cause.errorsTruncated);
      }
      setError(
        cause instanceof DatasetApiError && cause.kind === 'network'
          ? 'Import outcome is unknown. Reload the item list before trying the file again.'
          : message(cause),
      );
    } finally {
      setBusy(false);
    }
  }
  async function exportFile(format: 'csv' | 'json') {
    if (!dataset) return;
    await mutate(async () => {
      const blob = await datasetRequest<Blob>(
        tenantId,
        `/${dataset.id}/export?format=${format}`,
        {},
        'blob',
      );
      const href = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = href;
      link.download = `dataset-${dataset.id}.${format}`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(href), 1000);
    }, `${format.toUpperCase()} export downloaded.`);
  }

  return (
    <section className="max-w-4xl space-y-5">
      <nav className="flex gap-4">
        <Link className="underline" href={base}>
          Datasets
        </Link>
        {manager && (
          <Link className="underline" href={`${base}/new`}>
            Create dataset
          </Link>
        )}
      </nav>
      <h2 className="text-xl font-bold">
        {id === 'new' ? 'Create dataset' : dataset ? dataset.name : 'Datasets'}
      </h2>
      {error && (
        <p role="alert">
          {error}{' '}
          <button
            className="underline"
            onClick={() => void (id ? loadDetail() : loadList())}
          >
            Retry
          </button>
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {loading && <p role="status">Loading datasets…</p>}
      {!id && !loading && (
        <>
          <form
            className="flex gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              setOffset(0);
              setAppliedSearch(search.trim());
            }}
          >
            <label className="flex-1">
              Search names
              <input
                className={input}
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </label>
            <button className={button} type="submit">
              Search
            </button>
          </form>
          {datasets.map((row) => (
            <Link
              className="panel block p-4"
              key={row.id}
              href={`${base}/${row.id}`}
            >
              <strong>{row.name}</strong> · {row.status}
              <p>{row.description}</p>
              <small>Updated {new Date(row.updated_at).toLocaleString()}</small>
            </Link>
          ))}
          {!datasets.length && !error && <p>No datasets on this page.</p>}
          <div className="flex gap-2">
            <button
              className={button}
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - LIMIT))}
            >
              Previous
            </button>
            <span>Page {Math.floor(offset / LIMIT) + 1}</span>
            <button
              className={button}
              disabled={datasets.length < LIMIT}
              onClick={() => setOffset(offset + LIMIT)}
            >
              Next
            </button>
          </div>
        </>
      )}
      {id === 'new' && manager && !loading && (
        <div className="panel space-y-3 p-4">
          <label className="block">
            Name
            <input
              className={input}
              maxLength={255}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <label className="block">
            Description
            <textarea
              className={input}
              maxLength={2000}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </label>
          <button
            className={button}
            disabled={busy || !name.trim()}
            onClick={() => void createDataset()}
          >
            Create dataset
          </button>
        </div>
      )}
      {id === 'new' && !manager && <p role="alert">Access denied.</p>}
      {id && id !== 'new' && dataset && !loading && (
        <>
          <p>
            ID: <code>{dataset.id}</code> · {dataset.status} · Created{' '}
            {new Date(dataset.created_at).toLocaleString()}
          </p>
          {manager && (
            <div className="panel space-y-3 p-4">
              <h3 className="font-bold">Metadata</h3>
              <label className="block">
                Name
                <input
                  className={input}
                  maxLength={255}
                  disabled={dataset.status === 'archived'}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
              <label className="block">
                Description
                <textarea
                  className={input}
                  maxLength={2000}
                  disabled={dataset.status === 'archived'}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </label>
              <button
                className={button}
                disabled={busy || dataset.status === 'archived' || !name.trim()}
                onClick={() => void saveDataset()}
              >
                Save metadata
              </button>{' '}
              <button
                className={button}
                disabled={busy}
                onClick={() =>
                  void setArchive(
                    dataset.status === 'active' ? 'archive' : 'restore',
                  )
                }
              >
                {dataset.status === 'active' ? 'Archive' : 'Restore'}
              </button>
            </div>
          )}
          <div className="flex gap-2">
            <button
              className={button}
              disabled={busy}
              onClick={() => void exportFile('csv')}
            >
              Export CSV
            </button>
            <button
              className={button}
              disabled={busy}
              onClick={() => void exportFile('json')}
            >
              Export JSON
            </button>
          </div>
          <h3 className="text-lg font-bold">Items</h3>
          {items.map((item) => (
            <article className="panel space-y-2 p-4" key={item.id}>
              <strong>Item {item.ordinal + 1}</strong>
              <p className="whitespace-pre-wrap">{item.prompt}</p>
              {item.context && (
                <p className="whitespace-pre-wrap">Context: {item.context}</p>
              )}
              {item.reference_response && (
                <p className="whitespace-pre-wrap">
                  Reference: {item.reference_response}
                </p>
              )}
              {manager && dataset.status === 'active' && (
                <div className="flex gap-2">
                  <button
                    className={button}
                    disabled={busy}
                    onClick={() => editItem(item)}
                  >
                    Edit
                  </button>
                  <button
                    className={button}
                    disabled={busy}
                    onClick={() => void removeItem(item)}
                  >
                    Remove
                  </button>
                </div>
              )}
            </article>
          ))}
          {!items.length && !error && <p>No items on this page.</p>}
          <div className="flex gap-2">
            <button
              className={button}
              disabled={itemOffset === 0}
              onClick={() => setItemOffset(Math.max(0, itemOffset - LIMIT))}
            >
              Previous
            </button>
            <span>Page {Math.floor(itemOffset / LIMIT) + 1}</span>
            <button
              className={button}
              disabled={items.length < LIMIT}
              onClick={() => setItemOffset(itemOffset + LIMIT)}
            >
              Next
            </button>
          </div>
          {manager && dataset.status === 'active' && (
            <div className="panel space-y-3 p-4">
              <h3 className="font-bold">
                {editingItem ? 'Edit item' : 'Add item'}
              </h3>
              <label className="block">
                Prompt
                <textarea
                  className={input}
                  value={prompt}
                  onChange={(e) => setPrompt(e.target.value)}
                />
              </label>
              <label className="block">
                Context (optional)
                <textarea
                  className={input}
                  value={context}
                  onChange={(e) => setContext(e.target.value)}
                />
              </label>
              <label className="block">
                Reference response (optional)
                <textarea
                  className={input}
                  value={referenceResponse}
                  onChange={(e) => setReferenceResponse(e.target.value)}
                />
              </label>
              <button
                className={button}
                disabled={busy || !prompt.trim()}
                onClick={() => void saveItem()}
              >
                {editingItem ? 'Save item' : 'Add item'}
              </button>{' '}
              {editingItem && (
                <button className={button} disabled={busy} onClick={clearItem}>
                  Cancel edit
                </button>
              )}
            </div>
          )}
          {manager && dataset.status === 'active' && (
            <div className="panel space-y-3 p-4">
              <h3 className="font-bold">Import CSV or JSON</h3>
              <p>
                CSV headers: <code>prompt,context,reference_response</code>.
                JSON: an array of objects with the same fields. The server
                validates the whole file before importing any records.
              </p>
              <label className="block">
                File
                <input
                  className={input}
                  type="file"
                  accept=".csv,.json,text/csv,application/json"
                  onChange={(e) => {
                    setFile(e.target.files?.[0] ?? null);
                    setImportIssues([]);
                  }}
                />
              </label>
              <button
                className={button}
                disabled={busy || !file}
                onClick={() => void importFile()}
              >
                Import file
              </button>
              {importResult && (
                <p role="status">
                  Imported {importResult.imported_records} of{' '}
                  {importResult.total_records} records.
                </p>
              )}
              <ImportErrors issues={importIssues} truncated={errorsTruncated} />
            </div>
          )}
        </>
      )}
    </section>
  );
}
