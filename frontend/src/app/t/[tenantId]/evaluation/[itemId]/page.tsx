import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { EvaluationWorkspace } from '@/components/evaluation-workspace';
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ tenantId: string; itemId: string }>;
  searchParams: Promise<{ runId?: string; assignmentId?: string }>;
}) {
  const { tenantId, itemId } = await params;
  const { runId, assignmentId } = await searchParams;
  const session = await getSession();
  if (session.status !== 'authenticated')
    return <p role="alert">Workspace unavailable.</p>;
  const context = tenantContext(session.userId, session.memberships, tenantId);
  if (!context || context.membership.role === 'viewer')
    return <p role="alert">Evaluation access is unavailable.</p>;
  return (
    <EvaluationWorkspace
      itemId={itemId}
      tenantId={tenantId}
      reviewerId={context.userId}
      runId={runId}
      assignmentId={assignmentId}
    />
  );
}
