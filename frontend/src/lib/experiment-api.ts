import { ApiError, normalizeError } from './api';
import { csrfToken } from './csrf';

export type Experiment = {
  id: string;
  tenant_id: string;
  name: string;
  description: string | null;
  dataset_id: string;
  dataset_name: string;
  status: 'draft' | 'active' | 'archived';
  created_at: string;
  updated_at: string;
  models: {
    id: string;
    provider_configuration_id: string;
    configuration_name: string;
    provider: string;
    model_name: string;
  }[];
};

export type ProviderConfiguration = {
  id: string;
  name: string;
  provider: string;
  model: string | null;
  is_active: boolean;
};
export type ExperimentRun = {
  id: string;
  experiment_id: string;
  status: 'pending' | 'running' | 'completed' | 'failed' | 'cancelled';
  created_at: string;
  started_at?: string | null;
  completed_at?: string | null;
  total_combinations?: number;
  completed_combinations?: number;
  successful_combinations?: number;
  failed_combinations?: number;
  failure_summary?: string | null;
};

export type RunPage = {
  items: ExperimentRun[];
  total: number;
  limit: number;
  offset: number;
};

export type RunCombination = {
  dataset_item_id: string;
  experiment_run_item_id: string;
  ordinal: number;
  prompt: string;
  context: string | null;
  reference_response: string | null;
  experiment_model_id: string;
  experiment_run_model_id: string;
  provider_configuration_id: string | null;
  provider_name: string;
  model_name: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
  response_text: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  attempt_count: number;
  error_code: string | null;
  error_message: string | null;
};

export type CombinationPage = {
  items: RunCombination[];
  total: number;
  limit: number;
  offset: number;
};

export type RunSummary = {
  dataset_item_count: number;
  models: {
    experiment_model_id: string;
    provider_configuration_id: string | null;
    provider_name: string;
    model_name: string;
  }[];
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
};

export const selectableConfigurations = (items: ProviderConfiguration[]) =>
  items.filter((item) => item.is_active && Boolean(item.model?.trim()));

export async function experimentRequest<T>(
  tenantId: string,
  resource: 'experiments' | 'provider-configurations',
  path = '',
  body?: unknown,
  mutation: 'POST' | 'PATCH' = 'POST',
): Promise<T> {
  const method = body === undefined ? 'GET' : mutation;
  const headers = new Headers();
  if (method !== 'GET') {
    headers.set('content-type', 'application/json');
    headers.set('x-csrf-token', await csrfToken());
  }
  let response: Response;
  try {
    response = await fetch(
      `/api/experiments/${encodeURIComponent(tenantId)}/${resource}${path}`,
      {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        credentials: 'same-origin',
        cache: 'no-store',
      },
    );
  } catch {
    throw new ApiError('network');
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const error = normalizeError(response.status);
    error.code =
      typeof data?.error?.code === 'string' ? data.error.code : undefined;
    error.requestId = response.headers.get('x-request-id') ?? undefined;
    throw error;
  }
  return response.json() as Promise<T>;
}

export async function allConfigurations(
  tenantId: string,
): Promise<ProviderConfiguration[]> {
  const items: ProviderConfiguration[] = [];
  for (let offset = 0; ; offset += 100) {
    const page = await experimentRequest<ProviderConfiguration[]>(
      tenantId,
      'provider-configurations',
      `?limit=100&offset=${offset}`,
    );
    items.push(...page);
    if (page.length < 100) return selectableConfigurations(items);
  }
}
