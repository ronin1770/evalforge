import { EvaluationWorkspace } from '@/components/evaluation-workspace';
export default async function Page({
  params,
}: {
  params: Promise<{ itemId: string }>;
}) {
  const { itemId } = await params;
  return <EvaluationWorkspace itemId={itemId} />;
}
