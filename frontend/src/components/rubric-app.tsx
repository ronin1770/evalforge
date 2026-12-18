'use client';
import * as Dialog from '@radix-ui/react-dialog';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import {
  canManageRubrics,
  createDraftFromPublished,
  discardDraft,
  fixtures,
  freshCriterion,
  parseStore,
  previewTotal,
  publishDraft,
  saveDraft,
  scoreChoices,
  storageKey,
  validation,
  type RubricStore,
  type RubricVersion,
  type Scale,
} from '@/lib/rubrics';
import type { Role } from '@/lib/tenant';

type Props = {
  tenantId: string;
  role: Role;
  parts: string[];
  versionId?: string;
};
const field =
  'w-full rounded-lg border border-[var(--border)] bg-[var(--panel)] p-2';
const action =
  'rounded-lg border border-[var(--border)] px-3 py-2 hover:bg-black/5';
export function RubricApp({ tenantId, role, parts, versionId }: Props) {
  const router = useRouter();
  const base = `/t/${tenantId}/rubrics`;
  const allowed = canManageRubrics(role);
  const [store, setStore] = useState<RubricStore | null>(null);
  const [warning, setWarning] = useState('');
  const [notice, setNotice] = useState('');
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('all');
  const [editing, setEditing] = useState<RubricVersion | null>(null);
  const [dirty, setDirty] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [confirmPublish, setConfirmPublish] = useState(false);
  const [scores, setScores] = useState<Record<string, number>>({});
  const [switchIndex, setSwitchIndex] = useState<number | null>(null);
  useEffect(() => {
    let raw: string | null = null;
    try {
      raw = localStorage.getItem(storageKey(tenantId));
    } catch {
      queueMicrotask(() =>
        setWarning(
          'Browser storage is unavailable. Changes last only for this session.',
        ),
      );
    }
    const parsed = parseStore(raw, tenantId);
    if (raw !== null && !parsed)
      queueMicrotask(() =>
        setWarning(
          'Saved rubric data is invalid. It was left untouched; this session uses fixtures. Publishing is disabled to protect existing data.',
        ),
      );
    queueMicrotask(() => setStore(parsed ?? fixtures(tenantId)));
  }, [tenantId]);
  const blocked = warning.includes('Publishing is disabled');
  function commit(next: RubricStore, message: string) {
    if (blocked) return;
    setStore(next);
    try {
      localStorage.setItem(storageKey(tenantId), JSON.stringify(next));
      setNotice(message);
    } catch {
      setWarning(
        'Browser storage is unavailable. Changes last only for this session.',
      );
      setNotice(`${message} Session only.`);
    }
  }
  const id = parts[0];
  const mode = parts[1];
  const versions =
    store?.versions
      .filter((v) => v.rubricId === id)
      .sort((a, b) => b.version - a.version) ?? [];
  const draft = versions.find((v) => v.status === 'draft');
  const published = versions.find((v) => v.status === 'published');
  const selected =
    mode === 'preview'
      ? (versions.find((v) => v.id === versionId) ?? draft ?? published)
      : mode === 'edit'
        ? draft
        : (published ?? draft);
  useEffect(() => {
    if (mode === 'edit' && draft)
      queueMicrotask(() => {
        setEditing(structuredClone(draft));
        setDirty(false);
        setErrors({});
      });
  }, [mode, draft]);
  useEffect(() => {
    if (!dirty) return;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [dirty]);
  function change(next: RubricVersion) {
    setEditing(next);
    setDirty(true);
    setErrors(validation(next));
    setNotice('Unsaved changes');
  }
  function save() {
    if (!editing || !store || blocked) return;
    try {
      commit(
        saveDraft(store, { ...editing, updatedAt: new Date().toISOString() }),
        'Draft saved.',
      );
      setDirty(false);
      setErrors(validation(editing));
    } catch (e) {
      setWarning(String(e));
    }
  }
  function beginNew() {
    if (!store || !allowed || blocked) return;
    const rubricId = `${tenantId}-${crypto.randomUUID()}`;
    const now = new Date().toISOString();
    const v: RubricVersion = {
      id: `${rubricId}-v1`,
      rubricId,
      version: 1,
      status: 'draft',
      name: '',
      criteria: [],
      createdAt: now,
      updatedAt: now,
    };
    commit(saveDraft(store, v), 'Draft created.');
    router.push(`${base}/${rubricId}/edit`);
  }
  function fork() {
    if (!store || !id || !allowed || blocked) return;
    const [next] = createDraftFromPublished(store, id);
    commit(next, 'Draft version ready.');
    router.push(`${base}/${id}/edit`);
  }
  function publish() {
    if (!editing || !store || blocked) return;
    const found = validation(editing);
    setErrors(found);
    if (Object.keys(found).length) {
      setConfirmPublish(false);
      document.getElementById(Object.keys(found)[0])?.focus();
      return;
    }
    try {
      const saved = saveDraft(store, editing);
      commit(publishDraft(saved, editing.id), 'Rubric published.');
      setDirty(false);
      setConfirmPublish(false);
      router.push(`${base}/${editing.rubricId}`);
    } catch (e) {
      setWarning(String(e));
    }
  }
  function discard() {
    if (
      !editing ||
      !store ||
      !window.confirm('Discard this draft version and its changes?')
    )
      return;
    commit(discardDraft(store, editing.id), 'Draft discarded.');
    setDirty(false);
    router.push(base);
  }
  function navLink(href: string, label: string) {
    return (
      <Link
        className="underline"
        href={href}
        onClick={(e) => {
          if (dirty && !window.confirm('Discard unsaved changes?'))
            e.preventDefault();
        }}
      >
        {label}
      </Link>
    );
  }
  if (!store) return <p role="status">Loading rubrics…</p>;
  return (
    <div className="space-y-5">
      <p className="text-sm text-[var(--muted)]">
        Prototype: rubric changes are saved in this browser, not to the server.
      </p>
      {warning && (
        <p role="alert" className="rounded-lg bg-amber-100 p-3 text-amber-950">
          {warning}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {parts.length === 0 ? (
        <>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-xl font-bold">Rubrics</h2>
              <p>Browse scoring definitions and published versions.</p>
            </div>
            {allowed && (
              <button className={action} onClick={beginNew} disabled={blocked}>
                Create rubric
              </button>
            )}
          </div>
          {!allowed && (
            <p>Only Owners and Admins can create, edit, or publish rubrics.</p>
          )}
          <div className="flex flex-wrap gap-3">
            <label>
              Search rubrics
              <input
                className={field}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <label>
              Status
              <select
                className={field}
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              >
                <option value="all">All</option>
                <option value="draft">Draft</option>
                <option value="published">Published</option>
              </select>
            </label>
          </div>
          {store.versions.length === 0 ? (
            <p>No rubrics yet. Create one to get started.</p>
          ) : (
            (() => {
              const groups = [
                ...new Set(store.versions.map((v) => v.rubricId)),
              ].map((rubricId) =>
                store.versions
                  .filter((v) => v.rubricId === rubricId)
                  .sort((a, b) => b.version - a.version),
              );
              const shown = groups.filter(
                (g) =>
                  (filter === 'all' || g.some((v) => v.status === filter)) &&
                  g.some((v) =>
                    `${v.name} ${v.description ?? ''}`
                      .toLowerCase()
                      .includes(query.toLowerCase()),
                  ),
              );
              return shown.length ? (
                <ul className="grid gap-3">
                  {shown.map((g) => {
                    const latest = g.find((v) => v.status === 'published'),
                      active = g.find((v) => v.status === 'draft');
                    const top = latest ?? active!;
                    return (
                      <li className="panel p-4" key={top.rubricId}>
                        <Link
                          className="font-semibold underline"
                          href={`${base}/${top.rubricId}`}
                        >
                          {top.name || 'Untitled rubric'}
                        </Link>
                        <p className="text-sm">
                          {top.description || 'No description'} ·{' '}
                          {top.criteria.length} criteria · Updated{' '}
                          {top.updatedAt.slice(0, 10)}
                        </p>
                        <p className="text-sm">
                          {latest
                            ? `Published v${latest.version}`
                            : 'No published version'}
                          {active ? ` · Draft v${active.version}` : ''}
                        </p>
                        <div className="mt-2 flex gap-4">
                          {navLink(
                            `${base}/${top.rubricId}/preview`,
                            'Preview',
                          )}
                          {allowed &&
                            active &&
                            navLink(
                              `${base}/${top.rubricId}/edit`,
                              'Edit draft',
                            )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <p>No rubrics match your search or filter.</p>
              );
            })()
          )}
        </>
      ) : id === 'new' ? (
        <p>
          Use Create rubric on the list to start a draft.{' '}
          {navLink(base, 'Back to rubrics')}
        </p>
      ) : !versions.length ? (
        <p role="alert">Rubric not found. {navLink(base, 'Back to rubrics')}</p>
      ) : mode === 'edit' ? (
        !allowed ? (
          <p role="alert">
            Only Owners and Admins can edit rubrics.{' '}
            {navLink(`${base}/${id}`, 'View rubric')}
          </p>
        ) : !editing ? (
          <p role="status">Opening editor…</p>
        ) : (
          <>
            <div className="flex flex-wrap gap-4">
              {navLink(base, 'Rubrics')}
              {navLink(`${base}/${id}`, 'Detail')}
              {navLink(
                `${base}/${id}/preview?version=${editing.id}`,
                'Preview saved version',
              )}
            </div>
            <h2 className="text-xl font-bold">Edit draft v{editing.version}</h2>
            <label className="block">
              Rubric name
              <input
                id="name"
                className={field}
                value={editing.name}
                onChange={(e) => change({ ...editing, name: e.target.value })}
                aria-describedby={errors.name ? 'name-error' : undefined}
              />
            </label>
            {errors.name && (
              <p id="name-error" className="text-red-700">
                {errors.name}
              </p>
            )}
            <label className="block">
              Description
              <textarea
                className={field}
                value={editing.description ?? ''}
                onChange={(e) =>
                  change({ ...editing, description: e.target.value })
                }
              />
            </label>
            <section className="space-y-4">
              <h3 className="text-lg font-semibold">Criteria</h3>
              {editing.criteria.map((c, i) => {
                const update = (patch: Partial<typeof c>) =>
                  change({
                    ...editing,
                    criteria: editing.criteria.map((item, j) =>
                      j === i ? { ...item, ...patch } : item,
                    ),
                  });
                const scale = c.scale;
                return (
                  <div className="panel space-y-3 p-4" key={c.id}>
                    <h4 className="font-semibold">Criterion {i + 1}</h4>
                    <div className="flex flex-wrap gap-2">
                      <button
                        className={action}
                        disabled={i === 0}
                        onClick={() => {
                          const list = [...editing.criteria];
                          [list[i - 1], list[i]] = [list[i], list[i - 1]];
                          change({ ...editing, criteria: list });
                        }}
                      >
                        Move up
                      </button>
                      <button
                        className={action}
                        disabled={i === editing.criteria.length - 1}
                        onClick={() => {
                          const list = [...editing.criteria];
                          [list[i + 1], list[i]] = [list[i], list[i + 1]];
                          change({ ...editing, criteria: list });
                        }}
                      >
                        Move down
                      </button>
                      <button
                        className={action}
                        onClick={() =>
                          change({
                            ...editing,
                            criteria: editing.criteria.filter(
                              (x) => x.id !== c.id,
                            ),
                          })
                        }
                      >
                        Remove
                      </button>
                    </div>
                    <label className="block">
                      Name
                      <input
                        id={`criterion-${i}-name`}
                        className={field}
                        value={c.name}
                        onChange={(e) => update({ name: e.target.value })}
                        aria-describedby={
                          errors[`criterion-${i}-name`]
                            ? `criterion-${i}-name-error`
                            : undefined
                        }
                      />
                    </label>
                    {errors[`criterion-${i}-name`] && (
                      <p
                        id={`criterion-${i}-name-error`}
                        className="text-red-700"
                      >
                        {errors[`criterion-${i}-name`]}
                      </p>
                    )}
                    <label className="block">
                      Description
                      <textarea
                        className={field}
                        value={c.description ?? ''}
                        onChange={(e) =>
                          update({ description: e.target.value })
                        }
                      />
                    </label>
                    <label className="block">
                      Weight (%)
                      <input
                        id={`criterion-${i}-weight`}
                        type="number"
                        min="1"
                        max="100"
                        step="1"
                        className={field}
                        value={Number.isNaN(c.weight) ? '' : c.weight}
                        onChange={(e) =>
                          update({
                            weight:
                              e.target.value === ''
                                ? NaN
                                : Number(e.target.value),
                          })
                        }
                      />
                    </label>
                    {errors[`criterion-${i}-weight`] && (
                      <p className="text-red-700">
                        {errors[`criterion-${i}-weight`]}
                      </p>
                    )}
                    <label className="block">
                      Scale type
                      <select
                        className={field}
                        value={scale.type}
                        onChange={(e) => {
                          const type = e.target.value;
                          if (
                            (scale.type === 'numeric' &&
                              (scale.min !== 1 || scale.max !== 5)) ||
                            (scale.type === 'labeled' &&
                              scale.options.some((o) => o.label || o.value))
                          ) {
                            setSwitchIndex(i);
                            return;
                          }
                          update({
                            scale:
                              type === 'numeric'
                                ? { type: 'numeric', min: 1, max: 5 }
                                : {
                                    type: 'labeled',
                                    options: [
                                      {
                                        id: crypto.randomUUID(),
                                        label: '',
                                        value: 0,
                                      },
                                      {
                                        id: crypto.randomUUID(),
                                        label: '',
                                        value: 1,
                                      },
                                    ],
                                  },
                          });
                        }}
                      >
                        <option value="numeric">Numeric</option>
                        <option value="labeled">Custom labeled</option>
                      </select>
                    </label>
                    {scale.type === 'numeric' ? (
                      <div className="grid grid-cols-2 gap-3">
                        <label>
                          Minimum
                          <input
                            type="number"
                            step="1"
                            className={field}
                            value={scale.min}
                            onChange={(e) =>
                              update({
                                scale: {
                                  ...scale,
                                  min: Number(e.target.value),
                                },
                              })
                            }
                          />
                        </label>
                        <label>
                          Maximum
                          <input
                            type="number"
                            step="1"
                            className={field}
                            value={scale.max}
                            onChange={(e) =>
                              update({
                                scale: {
                                  ...scale,
                                  max: Number(e.target.value),
                                },
                              })
                            }
                          />
                        </label>
                      </div>
                    ) : (
                      <div className="space-y-2">
                        <p>
                          Options are scored from lowest to highest numeric
                          value.
                        </p>
                        {scale.options.map((o, j) => (
                          <div
                            className="grid gap-2 sm:grid-cols-[1fr_6rem_1fr_auto]"
                            key={o.id}
                          >
                            <input
                              aria-label={`Option ${j + 1} label`}
                              placeholder="Label"
                              className={field}
                              value={o.label}
                              onChange={(e) =>
                                update({
                                  scale: {
                                    ...scale,
                                    options: scale.options.map((x, k) =>
                                      k === j
                                        ? { ...x, label: e.target.value }
                                        : x,
                                    ),
                                  },
                                })
                              }
                            />
                            <input
                              aria-label={`Option ${j + 1} value`}
                              type="number"
                              placeholder="Value"
                              className={field}
                              value={o.value}
                              onChange={(e) =>
                                update({
                                  scale: {
                                    ...scale,
                                    options: scale.options.map((x, k) =>
                                      k === j
                                        ? {
                                            ...x,
                                            value: Number(e.target.value),
                                          }
                                        : x,
                                    ),
                                  },
                                })
                              }
                            />
                            <input
                              aria-label={`Option ${j + 1} description`}
                              placeholder="Description (optional)"
                              className={field}
                              value={o.description ?? ''}
                              onChange={(e) =>
                                update({
                                  scale: {
                                    ...scale,
                                    options: scale.options.map((x, k) =>
                                      k === j
                                        ? { ...x, description: e.target.value }
                                        : x,
                                    ),
                                  },
                                })
                              }
                            />
                            <button
                              className={action}
                              onClick={() =>
                                update({
                                  scale: {
                                    ...scale,
                                    options: scale.options.filter(
                                      (x) => x.id !== o.id,
                                    ),
                                  },
                                })
                              }
                            >
                              Remove option
                            </button>
                          </div>
                        ))}
                        <button
                          className={action}
                          onClick={() =>
                            update({
                              scale: {
                                ...scale,
                                options: [
                                  ...scale.options,
                                  {
                                    id: crypto.randomUUID(),
                                    label: '',
                                    value: 0,
                                  },
                                ],
                              },
                            })
                          }
                        >
                          Add option
                        </button>
                      </div>
                    )}
                    {errors[`criterion-${i}-scale`] && (
                      <p className="text-red-700">
                        {errors[`criterion-${i}-scale`]}
                      </p>
                    )}
                  </div>
                );
              })}
              <button
                className={action}
                onClick={() =>
                  change({
                    ...editing,
                    criteria: [...editing.criteria, freshCriterion()],
                  })
                }
              >
                Add criterion
              </button>
            </section>
            <p id="total" role="status">
              Total weight: {editing.criteria.reduce((n, c) => n + c.weight, 0)}
              % · Remaining:{' '}
              {100 - editing.criteria.reduce((n, c) => n + c.weight, 0)}%
            </p>
            {errors.total && <p className="text-red-700">{errors.total}</p>}
            {Object.keys(errors).length > 0 && (
              <div
                role="alert"
                className="rounded-lg bg-amber-100 p-3 text-amber-950"
              >
                <strong>Publishing needs attention:</strong>
                <ul className="list-inside list-disc">
                  {Object.values(errors).map((e, i) => (
                    <li key={i}>{e}</li>
                  ))}
                </ul>
              </div>
            )}
            <div className="flex flex-wrap gap-3">
              <button
                className={action}
                onClick={save}
                disabled={!dirty || blocked}
              >
                Save draft
              </button>
              <button
                className={action}
                onClick={() => {
                  if (dirty) save();
                  router.push(`${base}/${id}/preview?version=${editing.id}`);
                }}
              >
                Preview
              </button>
              <button
                className={action}
                onClick={() => {
                  const found = validation(editing);
                  setErrors(found);
                  if (Object.keys(found).length) {
                    document.getElementById(Object.keys(found)[0])?.focus();
                    return;
                  }
                  setConfirmPublish(true);
                }}
                disabled={blocked}
              >
                Publish
              </button>
              <button className={action} onClick={discard} disabled={blocked}>
                Discard draft
              </button>
            </div>
            <Dialog.Root open={confirmPublish} onOpenChange={setConfirmPublish}>
              <Dialog.Portal>
                <Dialog.Overlay className="fixed inset-0 bg-black/50" />
                <Dialog.Content className="fixed left-1/2 top-1/2 w-[min(90vw,30rem)] -translate-x-1/2 -translate-y-1/2 rounded-xl bg-[var(--panel)] p-6">
                  <Dialog.Title className="text-lg font-bold">
                    Publish rubric v{editing.version}?
                  </Dialog.Title>
                  <Dialog.Description>
                    This version becomes immutable. Future edits will create a
                    new draft.
                  </Dialog.Description>
                  <div className="mt-4 flex gap-3">
                    <button className={action} onClick={publish}>
                      Publish version
                    </button>
                    <Dialog.Close className={action}>Cancel</Dialog.Close>
                  </div>
                </Dialog.Content>
              </Dialog.Portal>
            </Dialog.Root>
            <Dialog.Root
              open={switchIndex !== null}
              onOpenChange={(o) => {
                if (!o) setSwitchIndex(null);
              }}
            >
              <Dialog.Portal>
                <Dialog.Overlay className="fixed inset-0 bg-black/50" />
                <Dialog.Content className="fixed left-1/2 top-1/2 w-[min(90vw,30rem)] -translate-x-1/2 -translate-y-1/2 rounded-xl bg-[var(--panel)] p-6">
                  <Dialog.Title className="text-lg font-bold">
                    Replace scale settings?
                  </Dialog.Title>
                  <Dialog.Description>
                    Existing scale settings for this criterion will be lost.
                  </Dialog.Description>
                  <div className="mt-4 flex gap-3">
                    <button
                      className={action}
                      onClick={() => {
                        if (switchIndex === null) return;
                        const i = switchIndex;
                        const c = editing.criteria[i];
                        const next: Scale =
                          c.scale.type === 'numeric'
                            ? {
                                type: 'labeled',
                                options: [
                                  {
                                    id: crypto.randomUUID(),
                                    label: '',
                                    value: 0,
                                  },
                                  {
                                    id: crypto.randomUUID(),
                                    label: '',
                                    value: 1,
                                  },
                                ],
                              }
                            : { type: 'numeric', min: 1, max: 5 };
                        change({
                          ...editing,
                          criteria: editing.criteria.map((x, j) =>
                            j === i ? { ...x, scale: next } : x,
                          ),
                        });
                        setSwitchIndex(null);
                      }}
                    >
                      Replace scale
                    </button>
                    <Dialog.Close className={action}>Cancel</Dialog.Close>
                  </div>
                </Dialog.Content>
              </Dialog.Portal>
            </Dialog.Root>
          </>
        )
      ) : mode === 'preview' ? (
        !selected ? (
          <p>Version not found.</p>
        ) : (
          <>
            <div className="flex gap-4">
              {navLink(base, 'Rubrics')}
              {navLink(`${base}/${id}`, 'Detail')}
            </div>
            <h2 className="text-xl font-bold">
              Preview: {selected.name || 'Untitled rubric'} v{selected.version}{' '}
              · {selected.status}
            </h2>
            <p className="rounded-lg bg-blue-100 p-3 text-blue-950">
              Preview only — no evaluation is saved.
            </p>
            {selected.criteria.map((c) => (
              <fieldset key={c.id} className="panel p-4">
                <legend className="font-semibold">
                  {c.name || 'Unnamed criterion'} · {c.weight}%
                </legend>
                <p>{c.description}</p>
                <div className="flex flex-wrap gap-3">
                  {scoreChoices(c.scale).map((o) => (
                    <label key={o.value}>
                      <input
                        type="radio"
                        name={c.id}
                        checked={scores[c.id] === o.value}
                        onChange={() =>
                          setScores({ ...scores, [c.id]: o.value })
                        }
                      />{' '}
                      {o.label}
                    </label>
                  ))}
                </div>
                {scoreChoices(c.scale).length < 2 && (
                  <p>Complete this scale in the editor to preview scores.</p>
                )}
              </fieldset>
            ))}
            <p role="status" className="font-bold">
              {previewTotal(selected, scores) === null
                ? 'Incomplete preview'
                : `Example weighted score: ${previewTotal(selected, scores)?.toFixed(1)} / 100`}
            </p>
          </>
        )
      ) : (
        <>
          <div className="flex gap-4">
            {navLink(base, 'Rubrics')}
            {selected &&
              navLink(
                `${base}/${id}/preview?version=${selected.id}`,
                'Preview',
              )}
          </div>
          <h2 className="text-xl font-bold">
            {selected?.name || 'Untitled rubric'}
          </h2>
          <p>{selected?.description}</p>
          <p>
            {selected?.status === 'published'
              ? `Published v${selected.version} · Read only`
              : `Draft v${selected?.version}`}
          </p>
          {!allowed && (
            <p>Only Owners and Admins can create, edit, or publish rubrics.</p>
          )}
          {allowed && !blocked && (
            <div className="flex flex-wrap gap-3">
              {draft
                ? navLink(`${base}/${id}/edit`, 'Edit draft')
                : published && (
                    <button className={action} onClick={fork}>
                      Create new draft version
                    </button>
                  )}
            </div>
          )}
          <h3 className="font-semibold">Criteria</h3>
          <ul className="list-inside list-disc">
            {selected?.criteria.map((c) => (
              <li key={c.id}>
                {c.name || 'Unnamed criterion'} · {c.weight}% · {c.scale.type}{' '}
                scale
              </li>
            ))}
          </ul>
          <h3 className="font-semibold">Version history</h3>
          <ul className="space-y-2">
            {versions.map((v) => (
              <li key={v.id} className="panel p-3">
                v{v.version} · {v.status} · Updated {v.updatedAt.slice(0, 10)}{' '}
                {v.id === published?.id && '· Latest published'} ·{' '}
                {navLink(`${base}/${id}/preview?version=${v.id}`, 'Preview')}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
