import Link from "next/link";
import { PageHeader } from "../ui/PageHeader";

/** Public edition: describe unavailable integrations without invoking private endpoints. */
export function IntegrationsPage({ title = "Integrations" }: { title?: string }) {
  return (
    <main className="auth-shell dashboard-shell applications-shell">
      <Link href="/" className="brand">StudentSuccessful</Link>
      <PageHeader title={title} />
      <section className="auth-card dashboard-card">
        <h2>Public portfolio mode</h2>
        <p>Live discovery, external accounts, automated application submission and operator review are not connected in this edition.</p>
        <p>The original service design is included for engineering review. Explore job discovery, fit analysis and manual application tracking using the sample workspace.</p>
        <Link className="secondary" href="/jobs">Browse jobs</Link>{" "}
        <Link className="secondary" href="/applications">Application tracker</Link>
      </section>
      <section className="auth-card dashboard-card">
        <h2>How the full system works</h2>
        <p>Discovery produces candidate job records. The verification pipeline checks source evidence, eligibility and freshness. Students review proposed updates before accepting them.</p>
      </section>
    </main>
  );
}
