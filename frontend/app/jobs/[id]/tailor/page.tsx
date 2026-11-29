import { isDemoModeEnabled } from "../../../../lib/demo/config";
import { IntegrationsPage } from "../../../../components/integrations/IntegrationsPage";
import { TailoredResumePage } from "../../../../components/jobs/TailoredResumePage";

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  if (isDemoModeEnabled()) return <IntegrationsPage title="Tailored resume files" />;
  const { id } = await params;
  return <TailoredResumePage jobId={id} />;
}
