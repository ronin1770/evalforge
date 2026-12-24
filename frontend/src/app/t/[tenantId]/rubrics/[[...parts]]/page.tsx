import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { ServerRubricApp } from '@/components/server-rubric-app';
export default async function RubricsPage({
  params,
  searchParams,
}: {
  params: Promise<{ tenantId: string; parts?: string[] }>;
  searchParams: Promise<{ version?: string }>;
}) {
  const { tenantId, parts = [] } = await params;
  const { version } = await searchParams;
  const session = await getSession();
  if (session.status !== 'authenticated')
    return <p role="alert">Workspace unavailable.</p>;
  const context = tenantContext(session.userId, session.memberships, tenantId);
  if (!context) return <p role="alert">Verified membership is required.</p>;
  return (
    <ServerRubricApp
      key={tenantId}
      tenantId={tenantId}
      role={context.membership.role}
      parts={parts}
      versionId={version}
    />
  );
}
