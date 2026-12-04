import { ExecutionDetail } from '@/presentation/execution-detail';

export default async function Page({ params }: Readonly<{ params: Promise<{ id: string }> }>) {
  const { id } = await params;
  return <ExecutionDetail id={id} />;
}
