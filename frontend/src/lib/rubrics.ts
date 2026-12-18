export type Scale =
  | { type: 'numeric'; min: number; max: number }
  | {
      type: 'labeled';
      options: {
        id: string;
        label: string;
        value: number;
        description?: string;
      }[];
    };
export type RubricCriterion = {
  id: string;
  name: string;
  description?: string;
  weight: number;
  scale: Scale;
};
export type RubricVersion = {
  id: string;
  rubricId: string;
  version: number;
  status: 'draft' | 'published';
  name: string;
  description?: string;
  criteria: RubricCriterion[];
  createdAt: string;
  updatedAt: string;
  publishedAt?: string;
};
export type RubricScoringDefinition = {
  versionId: string;
  criteria: RubricCriterion[];
};
export type RubricStore = { schema: 1; versions: RubricVersion[] };
export const canManageRubrics = (role: string) =>
  role === 'owner' || role === 'admin';
export const scoringDefinition = (
  v: RubricVersion,
): RubricScoringDefinition => ({
  versionId: v.id,
  criteria: structuredClone(v.criteria),
});
export const storageKey = (tenantId: string) =>
  `evalforge:rubrics:v1:${encodeURIComponent(tenantId)}`;
export const freshCriterion = (): RubricCriterion => ({
  id: crypto.randomUUID(),
  name: '',
  weight: 0,
  scale: { type: 'numeric', min: 1, max: 5 },
});
export function validation(v: RubricVersion): Record<string, string> {
  const e: Record<string, string> = {};
  if (!v.name.trim()) e.name = 'Enter a rubric name.';
  if (!v.criteria.length) e.criteria = 'Add at least one criterion.';
  const names = new Set<string>();
  let total = 0;
  v.criteria.forEach((c, i) => {
    const key = `criterion-${i}`;
    const name = c.name.trim().toLocaleLowerCase();
    if (!name) e[`${key}-name`] = 'Enter a criterion name.';
    else if (names.has(name))
      e[`${key}-name`] = 'Criterion names must be unique.';
    names.add(name);
    if (!Number.isInteger(c.weight) || c.weight < 1 || c.weight > 100)
      e[`${key}-weight`] = 'Use a whole weight from 1 to 100.';
    total += c.weight;
    if (c.scale.type === 'numeric') {
      if (
        !Number.isInteger(c.scale.min) ||
        !Number.isInteger(c.scale.max) ||
        c.scale.min >= c.scale.max
      )
        e[`${key}-scale`] =
          'Minimum and maximum must be whole numbers, with minimum lower than maximum.';
    } else {
      const options = c.scale.options;
      const labels = options.map((o) => o.label.trim().toLocaleLowerCase());
      const values = options.map((o) => o.value);
      if (
        options.length < 2 ||
        labels.some((l) => !l) ||
        new Set(labels).size !== labels.length ||
        values.some((n) => !Number.isFinite(n)) ||
        new Set(values).size !== values.length
      )
        e[`${key}-scale`] =
          'Add at least two options with distinct labels and numeric values.';
    }
  });
  if (total !== 100) e.total = `Weights must total 100%; currently ${total}%.`;
  return e;
}
export function scoreChoices(scale: Scale): { label: string; value: number }[] {
  if (scale.type === 'numeric')
    return Number.isInteger(scale.min) &&
      Number.isInteger(scale.max) &&
      scale.max > scale.min &&
      scale.max - scale.min <= 100
      ? Array.from({ length: scale.max - scale.min + 1 }, (_, i) => ({
          label: String(scale.min + i),
          value: scale.min + i,
        }))
      : [];
  return scale.options
    .filter((o) => o.label.trim() && Number.isFinite(o.value))
    .map((o) => ({ label: o.label, value: o.value }))
    .sort((a, b) => a.value - b.value);
}
export function previewTotal(
  v: RubricVersion,
  selections: Record<string, number>,
): number | null {
  if (
    Object.keys(validation(v)).length ||
    v.criteria.some((c) => !Object.hasOwn(selections, c.id))
  )
    return null;
  let sum = 0;
  for (const c of v.criteria) {
    const values = scoreChoices(c.scale).map((o) => o.value);
    const selected = selections[c.id];
    if (!values.includes(selected)) return null;
    const min = Math.min(...values),
      max = Math.max(...values);
    if (min === max) return null;
    sum += ((selected - min) / (max - min)) * c.weight;
  }
  return sum;
}
const date = '2026-12-18T00:00:00.000Z';
const criterion = (
  id: string,
  name: string,
  weight: number,
): RubricCriterion => ({
  id,
  name,
  weight,
  scale: { type: 'numeric', min: 1, max: 5 },
});
export function fixtures(tenantId: string): RubricStore {
  const p = (
    rubricId: string,
    version: number,
    name: string,
    criteria: RubricCriterion[],
  ): RubricVersion => ({
    id: `${rubricId}-v${version}`,
    rubricId,
    version,
    status: 'published',
    name,
    criteria,
    createdAt: date,
    updatedAt: date,
    publishedAt: date,
  });
  const a = p(`${tenantId}-support`, 1, 'Customer Support Quality', [
    criterion('accuracy', 'Accuracy', 40),
    criterion('relevance', 'Relevance', 30),
    criterion('clarity', 'Clarity', 20),
    criterion('safety', 'Safety', 10),
  ]);
  const b = p(`${tenantId}-helpful`, 1, 'Helpful Answer Review', [
    criterion('helpfulness', 'Helpfulness', 60),
    {
      id: 'tone',
      name: 'Tone',
      weight: 40,
      scale: {
        type: 'labeled',
        options: [
          { id: 'poor', label: 'Poor', value: 0 },
          { id: 'good', label: 'Good', value: 10 },
        ],
      },
    },
  ]);
  const draft = (source: RubricVersion): RubricVersion => ({
    ...structuredClone(source),
    id: `${source.rubricId}-v2`,
    version: 2,
    status: 'draft',
    publishedAt: undefined,
  });
  return {
    schema: 1,
    versions: [
      a,
      b,
      draft(b),
      {
        id: `${tenantId}-experimental-v1`,
        rubricId: `${tenantId}-experimental`,
        version: 1,
        status: 'draft',
        name: 'Experimental Rubric',
        criteria: [criterion('experimental', '', 90)],
        createdAt: date,
        updatedAt: date,
      },
      {
        id: `${tenantId}-empty-v1`,
        rubricId: `${tenantId}-empty`,
        version: 1,
        status: 'draft',
        name: 'Untitled rubric',
        criteria: [],
        createdAt: date,
        updatedAt: date,
      },
    ],
  };
}
export function validStore(
  value: unknown,
  tenantId: string,
): value is RubricStore {
  if (!value || typeof value !== 'object') return false;
  const s = value as RubricStore;
  if (s.schema !== 1 || !Array.isArray(s.versions)) return false;
  const ids = new Set<string>(),
    versions = new Set<string>(),
    drafts = new Set<string>();
  for (const v of s.versions) {
    if (
      !v ||
      typeof v !== 'object' ||
      typeof v.id !== 'string' ||
      typeof v.rubricId !== 'string' ||
      !v.rubricId.startsWith(`${tenantId}-`) ||
      !Number.isInteger(v.version) ||
      v.version < 1 ||
      !['draft', 'published'].includes(v.status) ||
      typeof v.name !== 'string' ||
      !Array.isArray(v.criteria) ||
      typeof v.createdAt !== 'string' ||
      typeof v.updatedAt !== 'string'
    )
      return false;
    if (
      ids.has(v.id) ||
      versions.has(`${v.rubricId}:${v.version}`) ||
      (v.status === 'draft' && drafts.has(v.rubricId))
    )
      return false;
    ids.add(v.id);
    versions.add(`${v.rubricId}:${v.version}`);
    if (v.status === 'draft') drafts.add(v.rubricId);
    if (
      v.status === 'published' &&
      (!v.publishedAt || Object.keys(validation(v)).length)
    )
      return false;
    if (
      v.criteria.some(
        (c) =>
          !c ||
          typeof c.id !== 'string' ||
          typeof c.name !== 'string' ||
          typeof c.weight !== 'number' ||
          !c.scale ||
          !['numeric', 'labeled'].includes(c.scale.type) ||
          (c.scale.type === 'labeled' && !Array.isArray(c.scale.options)),
      )
    )
      return false;
  }
  return true;
}
export function parseStore(
  raw: string | null,
  tenantId: string,
): RubricStore | null {
  if (raw === null) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    return validStore(parsed, tenantId) ? parsed : null;
  } catch {
    return null;
  }
}
export function saveDraft(
  store: RubricStore,
  draft: RubricVersion,
): RubricStore {
  if (
    draft.status !== 'draft' ||
    store.versions.some((v) => v.id === draft.id && v.status === 'published') ||
    store.versions.some(
      (v) =>
        v.rubricId === draft.rubricId &&
        v.status === 'draft' &&
        v.id !== draft.id,
    )
  )
    throw new Error('Draft conflicts with an existing version.');
  return {
    schema: 1,
    versions: [
      ...store.versions.filter((v) => v.id !== draft.id),
      structuredClone(draft),
    ],
  };
}
export function publishDraft(
  store: RubricStore,
  id: string,
  now = new Date().toISOString(),
): RubricStore {
  const draft = store.versions.find((v) => v.id === id && v.status === 'draft');
  if (!draft || Object.keys(validation(draft)).length)
    throw new Error('Complete the rubric before publishing.');
  const published: RubricVersion = {
    ...structuredClone(draft),
    status: 'published',
    updatedAt: now,
    publishedAt: now,
  };
  return {
    schema: 1,
    versions: store.versions.map((v) => (v.id === id ? published : v)),
  };
}
export function createDraftFromPublished(
  store: RubricStore,
  rubricId: string,
  now = new Date().toISOString(),
): [RubricStore, RubricVersion] {
  const existing = store.versions.find(
    (v) => v.rubricId === rubricId && v.status === 'draft',
  );
  if (existing) return [store, structuredClone(existing)];
  const latest = store.versions
    .filter((v) => v.rubricId === rubricId && v.status === 'published')
    .sort((a, b) => b.version - a.version)[0];
  if (!latest) throw new Error('Published rubric not found.');
  const version =
    Math.max(
      ...store.versions
        .filter((v) => v.rubricId === rubricId)
        .map((v) => v.version),
    ) + 1;
  const draft: RubricVersion = {
    ...structuredClone(latest),
    id: `${rubricId}-v${version}`,
    version,
    status: 'draft',
    createdAt: now,
    updatedAt: now,
    publishedAt: undefined,
  };
  return [saveDraft(store, draft), draft];
}
export function discardDraft(store: RubricStore, id: string): RubricStore {
  return {
    schema: 1,
    versions: store.versions.filter((v) => v.id !== id || v.status !== 'draft'),
  };
}
