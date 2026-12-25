'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useState } from 'react';
import { ApiError, errorMessage } from '@/lib/api';
import {
  evaluationAllPages,
  evaluationAllOffsetPages,
  evaluationRequest,
  jsonRequest,
} from '@/lib/evaluation-api';
import type { Role } from '@/lib/tenant';

type Criterion = {
  key: string;
  label: string;
  kind: 'numeric' | 'pass_fail' | 'labeled';
  weight: number;
  required: boolean;
  scale?: { min: number; max: number; step: number };
  options?: { id: string; label: string; value: number }[];
  allow_na: boolean;
  allow_unable: boolean;
  require_rationale: boolean;
  guidance: string;
};
type Rubric = {
  id: string;
  name: string;
  description: string | null;
  criteria: Criterion[];
  revision: number;
  status: string;
  lifecycle_status: string;
  latest_version?: number | null;
};
type Version = {
  id: string;
  version: number;
  name: string;
  description: string | null;
  criteria: Criterion[];
};
const blankCriterion = (): Criterion => ({
  key: `criterion_${crypto.randomUUID().replaceAll('-', '').slice(0, 8)}`,
  label: '',
  kind: 'numeric',
  weight: 100,
  required: true,
  scale: { min: 0, max: 5, step: 1 },
  allow_na: false,
  allow_unable: false,
  require_rationale: false,
  guidance: '',
});
const actionButton =
  'rounded-lg border border-[var(--border)] bg-[var(--panel)] px-3 py-2 hover:bg-black/5 disabled:cursor-not-allowed disabled:opacity-50';

export function ServerRubricApp({
  tenantId,
  role,
  parts,
}: {
  tenantId: string;
  role: Role;
  parts: string[];
  versionId?: string;
}) {
  const router = useRouter();
  const manager = role === 'owner' || role === 'admin';
  const base = `/t/${encodeURIComponent(tenantId)}/rubrics`;
  const id = parts[0];
  const [items, setItems] = useState<Rubric[]>([]);
  const [rubric, setRubric] = useState<Rubric | null>(null);
  const [versions, setVersions] = useState<Version[]>([]);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [criteria, setCriteria] = useState<Criterion[]>([blankCriterion()]);
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const load = useCallback(async () => {
    try {
      if (!id || id === 'new') {
        const rows = manager
          ? await evaluationAllPages<Rubric>(tenantId, 'rubrics')
          : await evaluationAllPages<Version>(tenantId, 'published-rubrics');
        setItems(
          manager
            ? (rows as Rubric[])
            : (rows as Version[]).map((v) => ({
                ...v,
                id: (v as Version & { rubric_id: string }).rubric_id,
                revision: 0,
                status: 'published',
                lifecycle_status: 'active',
                latest_version: v.version,
              })),
        );
      } else if (manager) {
        const [item, history] = await Promise.all([
          evaluationRequest<Rubric>(
            tenantId,
            `rubrics/${encodeURIComponent(id)}`,
          ),
          evaluationAllOffsetPages<Version>(
            tenantId,
            `rubrics/${encodeURIComponent(id)}/versions`,
          ),
        ]);
        setRubric(item);
        setVersions(history);
        setName(item.name);
        setDescription(item.description ?? '');
        setCriteria(item.criteria.length ? item.criteria : [blankCriterion()]);
      } else {
        setVersions(
          await evaluationAllOffsetPages<Version>(
            tenantId,
            `rubrics/${encodeURIComponent(id)}/versions`,
          ),
        );
      }
      setError('');
      setConflict(false);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setReady(true);
    }
  }, [tenantId, id, manager]);
  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);
  function fail(cause: unknown) {
    setError(
      cause instanceof ApiError && cause.code === 'invalid_rubric'
        ? 'Criteria must have unique keys and weights totaling 100 before publishing.'
        : errorMessage(cause),
    );
    setConflict(cause instanceof ApiError && cause.kind === 'conflict');
  }
  async function create() {
    setBusy(true);
    try {
      await evaluationRequest(
        tenantId,
        'rubrics',
        jsonRequest('POST', { name, description }),
      );
      router.push(base);
    } catch (cause) {
      fail(cause);
    } finally {
      setBusy(false);
    }
  }
  async function saveDraft(current: Rubric): Promise<Rubric> {
    const next = await evaluationRequest<Rubric>(
      tenantId,
      `rubrics/${encodeURIComponent(id)}`,
      {
        ...jsonRequest('POST', {
          name,
          description,
          criteria,
          expected_revision: current.revision,
        }),
        method: 'PATCH',
      },
    );
    setRubric(next);
    return next;
  }
  async function save() {
    if (!rubric) return;
    setBusy(true);
    try {
      await saveDraft(rubric);
      setError('');
      setConflict(false);
    } catch (cause) {
      fail(cause);
    } finally {
      setBusy(false);
    }
  }
  async function action(kind: 'publish' | 'archive') {
    if (!rubric) return;
    setBusy(true);
    try {
      const saved = kind === 'publish' ? await saveDraft(rubric) : rubric;
      await evaluationRequest(
        tenantId,
        `rubrics/${encodeURIComponent(id)}/${kind}`,
        jsonRequest(
          'POST',
          kind === 'publish' ? { expected_revision: saved.revision } : {},
          kind === 'publish' ? crypto.randomUUID() : undefined,
        ),
      );
      await load();
    } catch (cause) {
      fail(cause);
    } finally {
      setBusy(false);
    }
  }
  if (!ready) return <p role="status">Loading rubrics…</p>;
  return (
    <section className="space-y-4">
      <h2 className="text-xl font-bold">Rubrics</h2>
      {error && (
        <p role="alert">
          {error}{' '}
          {conflict
            ? 'Your edits remain here. Reloading will replace them with the server version.'
            : ''}{' '}
          <button className="underline" onClick={() => void load()}>
            Reload
          </button>
        </p>
      )}
      {!id ? (
        <>
          <p>
            <Link className="underline" href={`${base}/new`}>
              {manager ? 'Create rubric' : 'Browse published rubrics'}
            </Link>
          </p>
          {items.map((item) => (
            <Link
              className="panel block p-3"
              key={item.id}
              href={`${base}/${item.id}`}
            >
              {item.name} · {item.status}
            </Link>
          ))}
          {!items.length && <p>No rubrics available.</p>}
        </>
      ) : id === 'new' ? (
        manager ? (
          <div className="panel space-y-3 p-4">
            <label className="block">
              Name
              <input
                className="block w-full border p-2"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <label className="block">
              Description
              <textarea
                className="block w-full border p-2"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </label>
            <button
              disabled={busy || !name.trim()}
              onClick={() => void create()}
            >
              Create
            </button>
          </div>
        ) : (
          <p>Access denied.</p>
        )
      ) : (
        <>
          {manager && rubric && (
            <div className="panel space-y-3 p-4">
              <h3 className="font-bold">Draft · revision {rubric.revision}</h3>
              <label className="block">
                Name
                <input
                  className="block w-full border p-2"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
              <label className="block">
                Description
                <textarea
                  className="block w-full border p-2"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </label>
              {criteria.map((criterion, index) => (
                <div className="border-t p-2" key={criterion.key}>
                  <label>
                    Criterion label
                    <input
                      className="block w-full border p-2"
                      value={criterion.label}
                      onChange={(e) =>
                        setCriteria(
                          criteria.map((c, i) =>
                            i === index ? { ...c, label: e.target.value } : c,
                          ),
                        )
                      }
                    />
                  </label>
                  <label>
                    Weight
                    <input
                      type="number"
                      min="1"
                      max="100"
                      className="block border p-2"
                      value={criterion.weight}
                      onChange={(e) =>
                        setCriteria(
                          criteria.map((c, i) =>
                            i === index
                              ? { ...c, weight: Number(e.target.value) }
                              : c,
                          ),
                        )
                      }
                    />
                  </label>
                  <label>
                    Type
                    <select
                      className="block border p-2"
                      value={criterion.kind}
                      onChange={(e) =>
                        setCriteria(
                          criteria.map((c, i) =>
                            i === index
                              ? {
                                  ...c,
                                  kind: e.target.value as Criterion['kind'],
                                  scale:
                                    e.target.value === 'numeric'
                                      ? { min: 0, max: 5, step: 1 }
                                      : undefined,
                                  options:
                                    e.target.value === 'labeled'
                                      ? [
                                          { id: 'low', label: 'Low', value: 0 },
                                          {
                                            id: 'high',
                                            label: 'High',
                                            value: 1,
                                          },
                                        ]
                                      : undefined,
                                }
                              : c,
                          ),
                        )
                      }
                    >
                      <option value="numeric">Numeric 0–5</option>
                      <option value="pass_fail">Pass/fail</option>
                      <option value="labeled">Low/high</option>
                    </select>
                  </label>
                </div>
              ))}
              <div className="flex flex-wrap gap-3">
                <button
                  className={actionButton}
                  disabled={busy}
                  onClick={() =>
                    setCriteria([
                      ...criteria,
                      { ...blankCriterion(), weight: 1 },
                    ])
                  }
                >
                  Add criterion
                </button>
                <button
                  className={actionButton}
                  disabled={busy}
                  onClick={() => void save()}
                >
                  Save draft
                </button>
                <button
                  className={actionButton}
                  disabled={
                    busy ||
                    !criteria.every((c) => c.label.trim()) ||
                    criteria.reduce((sum, c) => sum + c.weight, 0) !== 100
                  }
                  onClick={() => void action('publish')}
                >
                  Publish saved draft
                </button>
                <button
                  className={actionButton}
                  disabled={busy}
                  onClick={() => void action('archive')}
                >
                  Archive
                </button>
              </div>
            </div>
          )}
          <h3 className="font-bold">Published version history</h3>
          {versions.map((v) => (
            <article className="panel p-3" key={v.id}>
              <strong>
                {v.name} v{v.version}
              </strong>
              <p>{v.description}</p>
              <ul>
                {v.criteria.map((c) => (
                  <li key={c.key}>
                    {c.label} · {c.weight}% · {c.kind}
                  </li>
                ))}
              </ul>
            </article>
          ))}
          {!versions.length && <p>No published versions.</p>}
        </>
      )}
    </section>
  );
}
