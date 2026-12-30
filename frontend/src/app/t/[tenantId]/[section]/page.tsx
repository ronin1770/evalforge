import { forbidden, notFound, redirect } from 'next/navigation';
import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { hasPermission } from '@/lib/permissions';
import { landingFor } from '@/lib/navigation';
import { OverviewApp } from '@/components/overview-app';
import { UsersDirectory } from '@/components/users-directory';

export default async function SectionPage({
  params,
}: {
  params: Promise<{ tenantId: string; section: string }>;
}) {
  const { tenantId, section } = await params;
  const session = await getSession();
  if (session.status === 'unauthenticated') redirect('/login');
  if (session.status !== 'authenticated')
    return (
      <p role="alert">Workspace temporarily unavailable. Please try again.</p>
    );
  const context = tenantContext(session.userId, session.memberships, tenantId);
  if (!context) forbidden();
  const role = context.membership.role;
  if (section === 'dashboard') {
    if (role === 'evaluator') redirect(`/t/${tenantId}/${landingFor(role)}`);
    return <OverviewApp key={tenantId} tenantId={tenantId} role={role} />;
  }
  if (section === 'users' && hasPermission(role, 'directory:read'))
    return <UsersDirectory key={tenantId} tenantId={tenantId} tenantName={context.membership.tenant_name} callerRole={role} callerUserId={session.userId} />;
  if (section === 'settings' && hasPermission(role, 'tenant:update'))
    return <p>Workspace settings are being prepared.</p>;
  if (section === 'profile' && role === 'evaluator')
    return <p>Account profile is being prepared.</p>;
  if (section === 'help') return <p>Help is being prepared.</p>;
  if (['users', 'settings', 'profile'].includes(section)) forbidden();
  notFound();
}
