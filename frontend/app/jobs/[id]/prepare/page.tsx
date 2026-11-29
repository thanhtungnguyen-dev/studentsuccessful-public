import { ApplicationPreparationPage } from "../../../../components/jobs/ApplicationPreparationPage";

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ApplicationPreparationPage jobId={id} />;
}
