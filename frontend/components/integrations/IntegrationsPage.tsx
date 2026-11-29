"use client";

import Link from "next/link";
import { PageHeader } from "../ui/PageHeader";

/** Public portfolio edition: private integration endpoints and inboxes are intentionally disconnected. */
export function IntegrationsPage() {
  return (
    <main className="auth-shell dashboard-shell applications-shell">
      <Link href="/" className="brand">StudentSuccessful</Link>
      <PageHeader title="Integrations" description="Explore the architecture of external career discovery and application tracking." />
      <section className="auth-card dashboard-card"><h2>Job discovery</h2><p>External discovery agents provide candidate job records. A verification pipeline validates source evidence, eligibility and freshness before publication.</p></section>
      <section className="auth-card dashboard-card"><h2>Application and profile updates</h2><p>Proposed updates are reviewed by the user before being accepted. Live account connections and private imports are disabled in this public edition.</p></section>
    </main>
  );
}
