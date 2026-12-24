import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { ServerEvaluationWorkspace } from '@/components/server-evaluation-workspace';
export default async function Page({
  params,
}: {
  params: Promise<{ tenantId: string; itemId: string }>;
}) {
  const { tenantId, itemId } = await params;
  const session = await getSession();
  if (session.status !== 'authenticated')
    return <p role="alert">Workspace unavailable.</p>;
  const context = tenantContext(session.userId, session.memberships, tenantId);
  if (!context || context.membership.role === 'viewer')
    return <p role="alert">Evaluation access is unavailable.</p>;
  return (
    <ServerEvaluationWorkspace
      key={`${tenantId}:${itemId}`}
      tenantId={tenantId}
      taskId={itemId}
    />
  );
}
