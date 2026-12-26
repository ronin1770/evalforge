import { forbidden, redirect } from 'next/navigation';
import { getSession } from '@/lib/session';
import { tenantContext } from '@/lib/tenant';
import { hasPermission } from '@/lib/permissions';
import { SubmissionDetail } from '@/components/submission-detail';

export default async function Page({
  params,
}: {
  params: Promise<{ tenantId: string; submissionId: string }>;
}) {
  const { tenantId, submissionId } = await params;
  const session = await getSession();
  if (session.status === 'unauthenticated') redirect('/login');
  if (session.status !== 'authenticated')
    return <p role="alert">Workspace temporarily unavailable.</p>;
  const context = tenantContext(session.userId, session.memberships, tenantId);
  if (!context || !hasPermission(context.membership.role, 'evaluation:perform'))
    forbidden();
  return (
    <SubmissionDetail
      key={`${tenantId}:${submissionId}`}
      tenantId={tenantId}
      submissionId={submissionId}
    />
  );
}
