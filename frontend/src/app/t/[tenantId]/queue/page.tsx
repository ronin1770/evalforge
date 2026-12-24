import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { ServerQueueApp } from '@/components/server-queue-app';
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
  if (context.membership.role === 'viewer')
    return <p role="alert">Evaluation queue unavailable.</p>;
  return <ServerQueueApp key={tenantId} tenantId={tenantId} />;
}
