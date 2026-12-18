import { redirect } from 'next/navigation';
import { getSession } from '@/lib/session';
import { Shell } from '@/components/shell';
import { tenantContext } from '@/lib/tenant';

export default async function WorkspaceLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ tenantId: string }>;
}) {
  const { tenantId } = await params;
  const session = await getSession();
  if (session.status === 'unauthenticated') redirect('/login');
  if (session.status !== 'authenticated')
    return (
      <main id="main" className="p-8" role="alert">
        Workspace temporarily unavailable. Please try again.
      </main>
    );
  const context = tenantContext(session.userId, session.memberships, tenantId);
  if (!context)
    return (
      <main id="main" className="p-8" role="alert">
        Workspace unavailable. Verified membership is required.
      </main>
    );
  return (
    <Shell context={context} section="dashboard">
      {children}
    </Shell>
  );
}
