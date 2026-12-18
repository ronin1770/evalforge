import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { AssignmentsApp } from '@/components/assignments-app';
export default async function Page({
  params,
}: {
  params: Promise<{ tenantId: string; parts?: string[] }>;
}) {
  const { tenantId, parts = [] } = await params;
  const session = await getSession();
  if (session.status !== 'authenticated')
    return <p role="alert">Workspace unavailable.</p>;
  const context = tenantContext(session.userId, session.memberships, tenantId);
  if (!context) return <p role="alert">Verified membership is required.</p>;
  return (
    <AssignmentsApp
      tenantId={tenantId}
      userId={context.userId}
      role={context.membership.role}
      parts={parts}
    />
  );
}
