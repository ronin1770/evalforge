import { getSession } from '@/lib/session';
import { forbidden } from 'next/navigation';
import { hasPermission } from '@/lib/permissions';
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
  if (!context || !hasPermission(context.membership.role, 'evaluation:perform'))
    forbidden();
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
