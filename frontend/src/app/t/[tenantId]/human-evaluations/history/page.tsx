import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { ServerHumanEvaluationsApp } from '@/components/server-human-evaluations-app';
export default async function Page({
  params,
}: {
  params: Promise<{ tenantId: string }>;
}) {
  const { tenantId } = await params;
  const session = await getSession();
  if (session.status !== 'authenticated')
    return <p role="alert">Workspace unavailable.</p>;
  const context = tenantContext(session.userId, session.memberships, tenantId);
  if (!context) return <p role="alert">Verified membership is required.</p>;
  return (
    <ServerHumanEvaluationsApp
      key={tenantId}
      tenantId={tenantId}
      userId={context.userId}
      role={context.membership.role}
      history
    />
  );
}
