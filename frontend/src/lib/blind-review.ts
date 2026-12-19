import type { Assignment } from './assignments';
import type { EvaluationItem } from './evaluation';

/** Evaluator presentation data. Raw model fields are deliberately excluded. */
export type BlindResponse = Omit<
  EvaluationItem,
  'provider' | 'modelId' | 'metadata'
> & {
  label: string;
};

export function presentationOrder(assignment: Assignment): string[] {
  const ids = assignment.entries.map((entry) => entry.responseId);
  const order = assignment.presentationOrder ?? ids;
  if (
    new Set(ids).size !== ids.length ||
    order.length !== ids.length ||
    new Set(order).size !== order.length ||
    order.some((id) => !ids.includes(id))
  ) {
    throw new Error(
      'Assignment presentation order is invalid. Refresh or ask a workspace manager to repair this demo assignment.',
    );
  }
  return order;
}

export function responseLabel(
  assignment: Assignment,
  responseId: string,
): string {
  const index = presentationOrder(assignment).indexOf(responseId);
  if (index < 0)
    throw new Error(
      'Response is missing from this assignment. Refresh your queue.',
    );
  return `Response ${String.fromCharCode(65 + index)}`;
}

export function blindResponse(
  item: EvaluationItem,
  label: string,
): BlindResponse {
  const {
    id,
    datasetItemId,
    prompt,
    context,
    referenceResponse,
    modelResponse,
    responseStatus,
  } = item;
  return {
    id,
    datasetItemId,
    prompt,
    context,
    referenceResponse,
    modelResponse,
    responseStatus,
    label,
  };
}
