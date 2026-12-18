import { EvaluationWorkspace } from '@/components/evaluation-workspace';
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ itemId: string }>;
  searchParams: Promise<{ tenantId?: string; reviewerId?: string }>;
}) {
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
