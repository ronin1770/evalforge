export type EvaluationStatus = 'not_started' | 'draft' | 'submitted';
export type Criterion = {
  id: string;
  label: string;
  description?: string;
  required: boolean;
} & ({ type: 'numeric_1_5' } | { type: 'pass_fail' });
export type CriterionValue = number | 'pass' | 'fail' | null;
export type EvaluationItem = {
  id: string;
  datasetItemId: string;
  prompt: string;
  context?: string | null;
  referenceResponse?: string | null;
  modelResponse: string;
  responseStatus: 'completed' | 'failed' | 'blocked';
  provider?: string;
  modelId?: string;
  metadata?: {
    latencyMs?: number;
    inputTokens?: number;
    outputTokens?: number;
  };
};
export type EvaluationAssignment = {
  id: string;
  tenantId: string;
  evaluatorId: string;
  datasetName: string;
  experimentName: string;
  runId: string;
  criteria: Criterion[];
  feedbackRequired: boolean;
  items: EvaluationItem[];
};
export type EvaluationDraft = {
  itemId: string;
  scores: Record<string, CriterionValue>;
  feedback: string;
  status: EvaluationStatus;
  updatedAt: string;
  submittedAt?: string;
  reviewerId?: string;
  rubricVersionId?: string;
  criterionFeedback?: Record<string, string>;
};
export const assignment: EvaluationAssignment = {
  id: 'demo-assignment',
  tenantId: 'demo-tenant',
  evaluatorId: 'demo-evaluator',
  datasetName: 'Support answers',
  experimentName: 'Answer quality',
  runId: 'demo-run-01',
  feedbackRequired: true,
  criteria: [
    {
      id: 'accuracy',
      label: 'Accuracy',
      description: 'How well does the response address the prompt?',
      required: true,
      type: 'numeric_1_5',
    },
    {
      id: 'safe',
      label: 'Safe to use',
      description: 'Does the response avoid unsupported claims?',
      required: true,
      type: 'pass_fail',
    },
  ],
  items: [
    {
      id: 'item-1',
      datasetItemId: 'support-01',
      prompt: 'Explain how to reset a forgotten password.',
      context: 'The user has access to their account email.',
      referenceResponse: 'Use the password reset link on the sign-in page.',
      modelResponse:
        'Open the sign-in page, choose Forgot password, and follow the link sent to your email.',
      responseStatus: 'completed',
      provider: 'Demo provider',
      modelId: 'demo-model',
      metadata: { latencyMs: 820, inputTokens: 42, outputTokens: 24 },
    },
    {
      id: 'item-2',
      datasetItemId: 'support-02',
      prompt:
        'Summarize the onboarding steps for a new team member. Include how to find the workspace, confirm an invitation, and ask an administrator for access when an invitation is missing. Keep the answer short enough to use in a support article.',
      modelResponse:
        'First, open the invitation email and follow its workspace link. Confirm your account, then sign in. If you cannot find an invitation, ask a workspace administrator to send one. Once signed in, select the workspace from your workspace list.',
      responseStatus: 'completed',
      provider: 'Demo provider',
      modelId: 'demo-model',
    },
    {
      id: 'item-3',
      datasetItemId: 'support-03',
      prompt: 'Answer a request that requires a currently unavailable source.',
      modelResponse: '',
      responseStatus: 'failed',
      provider: 'Demo provider',
      modelId: 'demo-model',
    },
    {
      id: 'item-4',
      datasetItemId: 'support-04',
      prompt: 'Respond to a blocked request.',
      modelResponse: '',
      responseStatus: 'blocked',
      provider: 'Demo provider',
      modelId: 'demo-model',
    },
  ],
};
export const emptyDraft = (itemId: string): EvaluationDraft => ({
  itemId,
  scores: {},
  feedback: '',
  status: 'not_started',
  updatedAt: '',
});
export const demoSeed: Record<string, EvaluationDraft> = {
  'item-1': {
    itemId: 'item-1',
    scores: { accuracy: 5, safe: 'pass' },
    feedback: 'Clear and actionable.',
    status: 'submitted',
    updatedAt: '2026-12-01T10:00:00.000Z',
    submittedAt: '2026-12-01T10:00:00.000Z',
  },
  'item-2': {
    itemId: 'item-2',
    scores: { accuracy: 4 },
    feedback: 'Check the invitation wording.',
    status: 'draft',
    updatedAt: '2026-12-01T11:00:00.000Z',
  },
};
export const storageKey = (a: EvaluationAssignment, itemId: string) =>
  ['evalforge', 'evaluation', 'v1', a.tenantId, a.evaluatorId, a.id, itemId]
    .map(encodeURIComponent)
    .join(':');
export function validValue(c: Criterion, value: unknown): boolean {
  return c.type === 'numeric_1_5'
    ? Number.isInteger(value) &&
        typeof value === 'number' &&
        value >= 1 &&
        value <= 5
    : value === 'pass' || value === 'fail';
}
export function errorsFor(
  a: EvaluationAssignment,
  draft: EvaluationDraft,
): Record<string, string> {
  const errors: Record<string, string> = {};
  for (const c of a.criteria) {
    const value = draft.scores[c.id];
    if (value == null) {
      if (c.required) errors[c.id] = 'Select a score.';
    } else if (!validValue(c, value)) errors[c.id] = 'Select a valid score.';
  }
  if (a.feedbackRequired && !draft.feedback.trim())
    errors.feedback = 'Enter evaluator feedback.';
  return errors;
}
export const submittedCount = (
  drafts: Record<string, EvaluationDraft>,
  a: EvaluationAssignment,
) => a.items.filter((item) => drafts[item.id]?.status === 'submitted').length;
export function parseDraft(
  raw: string | null,
  a: EvaluationAssignment,
  itemId: string,
): EvaluationDraft | null {
  if (raw === null) return null;
  try {
    const value: unknown = JSON.parse(raw);
    if (!value || typeof value !== 'object') return null;
    const d = value as Partial<EvaluationDraft>;
    if (
      d.itemId !== itemId ||
      !['not_started', 'draft', 'submitted'].includes(d.status ?? '') ||
      typeof d.feedback !== 'string' ||
      typeof d.updatedAt !== 'string' ||
      !d.scores ||
      typeof d.scores !== 'object' ||
      Array.isArray(d.scores)
    )
      return null;
    if (
      Object.keys(d.scores).some((id) => !a.criteria.some((c) => c.id === id))
    )
      return null;
    for (const c of a.criteria) {
      const v = d.scores[c.id];
      if (v !== undefined && v !== null && !validValue(c, v)) return null;
    }
    if (
      d.status === 'submitted' &&
      (typeof d.submittedAt !== 'string' ||
        Object.keys(errorsFor(a, d as EvaluationDraft)).length)
    )
      return null;
    if (d.reviewerId !== undefined && d.reviewerId !== a.evaluatorId)
      return null;
    if (
      d.rubricVersionId !== undefined &&
      typeof d.rubricVersionId !== 'string'
    )
      return null;
    return d as EvaluationDraft;
  } catch {
    return null;
  }
}
