import { getSession } from '@/lib/session';
import { forbidden } from 'next/navigation';
import { hasPermission } from '@/lib/permissions';
import { tenantContext } from '@/lib/tenant';
import { ServerAssignmentsApp } from '@/components/server-assignments-app';
import { ServerQueueApp } from '@/components/server-queue-app';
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
  if (parts[0] === 'queue')
    return context.membership.role === 'viewer' ? (
      <p role="alert">Evaluation queue unavailable.</p>
    ) : (
      <ServerQueueApp key={tenantId} tenantId={tenantId} />
    );
  if (!hasPermission(context.membership.role, 'assignment:manage')) forbidden();
  return (
    <ServerAssignmentsApp key={tenantId} tenantId={tenantId} parts={parts} />
  );
}
