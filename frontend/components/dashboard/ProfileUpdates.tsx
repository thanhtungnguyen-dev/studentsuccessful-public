"use client";

import { useEffect, useState } from "react";

import { apiClient, authErrorMessage, type ProfileProposal } from "../../lib/api/client";
import { isDemoModeEnabled } from "../../lib/demo/config";

const KIND_LABELS: Record<string, string> = {
  PROFILE: "Personal information",
  EDUCATION: "Education",
  EMPLOYMENT: "Work experience",
  PROJECT: "Project",
  SKILLS: "Skills",
};

/** One readable line per proposed change, from the change itself (never invented). */
export function proposalSummary(item: Pick<ProfileProposal, "kind" | "payload">): string {
  const data = (item.payload ?? {}) as Record<string, unknown>;
  const text = (key: string) => (typeof data[key] === "string" ? (data[key] as string) : "");
  switch (item.kind) {
    case "EDUCATION": return [text("institution_name"), text("major")].filter(Boolean).join(" · ");
    case "EMPLOYMENT": return [text("job_title"), text("employer_name")].filter(Boolean).join(" at ");
    case "PROJECT": return text("title");
    case "SKILLS": return Array.isArray(data.custom_values) ? (data.custom_values as string[]).join(", ") : "";
    default: return Object.keys(data).map((key) => key.replaceAll("_", " ")).join(", ");
  }
}

/** Profile updates an AI sent through your private inbox. Nothing changes until you accept. */
export function ProfileUpdates() {
  const [items, setItems] = useState<ProfileProposal[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (isDemoModeEnabled()) return;
    let active = true;
    apiClient.listProfileProposals().then((rows) => { if (active) setItems(rows); }).catch(() => {});
    return () => { active = false; };
  }, []);

  if (!items || items.length === 0) return null;

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await action();
      setItems(await apiClient.listProfileProposals());
      window.dispatchEvent(new Event("ss:automation-changed"));
    } catch (reason) {
      setError(authErrorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="auth-card dashboard-card profile-updates" aria-labelledby="profile-updates-heading">
      <header className="profile-updates-head">
        <div>
          <h2 id="profile-updates-heading">Profile updates from your AI</h2>
          <p className="muted">{items.length} waiting. Nothing changes until you accept.</p>
        </div>
        <button className="primary" type="button" disabled={busy} onClick={() => void run(() => apiClient.acceptAllProfileProposals())}>
          {busy ? "Saving…" : "Accept all"}
        </button>
      </header>
      {error ? <p role="alert" className="auth-error">{error}</p> : null}
      <ul className="profile-updates-list">
        {items.map((item) => (
          <li key={item.id}>
            <div>
              <strong>{KIND_LABELS[item.kind] ?? item.kind}</strong>
              <p className="muted">{proposalSummary(item) || "Details in the change"} · from {item.source_agent.charAt(0) + item.source_agent.slice(1).toLowerCase()}</p>
            </div>
            <div className="profile-updates-actions">
              <button className="secondary" type="button" disabled={busy} onClick={() => void run(() => apiClient.decideProfileProposal(item.id, "accept"))}>Accept</button>
              <button className="secondary" type="button" disabled={busy} onClick={() => void run(() => apiClient.decideProfileProposal(item.id, "reject"))}>Dismiss</button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
