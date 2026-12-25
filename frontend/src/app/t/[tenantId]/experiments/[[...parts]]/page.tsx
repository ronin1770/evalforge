import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { ExperimentApp } from '@/components/experiment-app';

export default async function ExperimentsPage({
  params,
}: {
  params: Promise<{ tenantId: string; parts?: string[] }>;
}) {
  const { tenantId, parts = [] } = await params;
  const session = await getSession();
  if (session.status !== 'authenticated')
    return <p role="alert">Workspace unavailable.</p>;
  const context = tenantContext(session.userId, session.memberships, tenantId);
  if (
    !context ||
    !['owner', 'admin', 'viewer'].includes(context.membership.role)
  )
    return <p role="alert">Access denied.</p>;
  const canManage = ['owner', 'admin'].includes(context.membership.role);
  if (!canManage && parts[0] === 'new')
    return <p role="alert">Access denied.</p>;
  if (
    (parts.length > 1 &&
      !(
        parts[1] === 'runs' &&
        (parts.length === 2 ||
          (parts.length === 3 && /^[0-9a-f-]{36}$/i.test(parts[2])))
      )) ||
    (parts[0] && parts[0] !== 'new' && !/^[0-9a-f-]{36}$/i.test(parts[0]))
  )
    return <p role="alert">Experiment not found.</p>;
  return (
    <ExperimentApp
      key={`${tenantId}:${parts[0] ?? ''}`}
      tenantId={tenantId}
      parts={parts}
      canManage={canManage}
    />
  );
}
