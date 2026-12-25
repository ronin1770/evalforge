import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { DatasetApp } from '@/components/dataset-app';

export default async function DatasetsPage({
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
    <DatasetApp
      key={`${tenantId}:${parts[0] ?? ''}`}
      tenantId={tenantId}
      role={context.membership.role}
      parts={parts}
    />
  );
}
