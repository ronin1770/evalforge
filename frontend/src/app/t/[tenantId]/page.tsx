import { redirect } from 'next/navigation';
import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { landingFor } from '@/lib/navigation';

export default async function TenantHome({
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
  if (!context) return <p role="alert">Workspace unavailable.</p>;
  redirect(`/t/${tenantId}/${landingFor(context.membership.role)}`);
}
