import { forbidden, redirect } from 'next/navigation';
import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { hasPermission } from '@/lib/permissions';

export default async function CreateEvaluation({
  params,
}: {
  params: Promise<{ tenantId: string }>;
}) {
  const { tenantId } = await params;
  const session = await getSession();
  if (session.status === 'unauthenticated') redirect('/login');
  if (session.status !== 'authenticated')
    return <p role="alert">Workspace temporarily unavailable.</p>;
  const context = tenantContext(session.userId, session.memberships, tenantId);
  if (!context || !hasPermission(context.membership.role, 'experiment:manage'))
    forbidden();
  return <p>The Create Evaluation workflow is not yet available.</p>;
}
