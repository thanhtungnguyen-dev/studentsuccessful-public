import { TailoredResumePage } from "../../../../components/jobs/TailoredResumePage";

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <TailoredResumePage jobId={id} />;
}
