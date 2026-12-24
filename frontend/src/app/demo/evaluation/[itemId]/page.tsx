import { EvaluationWorkspace } from '@/components/evaluation-workspace';
import { notFound } from 'next/navigation';
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ itemId: string }>;
  searchParams: Promise<{ tenantId?: string; reviewerId?: string }>;
}) {
  if (process.env.NODE_ENV === 'production') notFound();
  const { itemId } = await params;
  const { tenantId, reviewerId } = await searchParams;
  return (
    <EvaluationWorkspace
      itemId={itemId}
      tenantId={tenantId}
      reviewerId={reviewerId}
    />
  );
}
