"use client";
import { LoadingState } from "../ui/LoadingState";

import { useEffect, useState } from "react";

import {
  ApiError,
  apiClient,
  authErrorMessage,
  type MailImportRequest,
  type MailImportResult,
  type MailProposal,
  type MailProposalList,
} from "../../lib/api/client";

const EVENT_LABELS: Record<string, string> = {
  APPLICATION_RECEIVED: "Application received",
  ASSESSMENT_INVITE: "Online assessment invitation",
  ASSESSMENT_COMPLETED: "Assessment received",
  RECRUITER_SCREEN_INVITE: "Recruiter screen invitation",
  INTERVIEW_R1_INVITE: "First-round interview invitation",
  INTERVIEW_R1_COMPLETED: "First-round interview completed",
  INTERVIEW_R2_INVITE: "Second-round interview invitation",
  INTERVIEW_R2_COMPLETED: "Second-round interview completed",
  ADDITIONAL_INTERVIEW: "Additional interview round",
  OFFER: "Offer",
  REJECTION: "Rejection",
  WITHDRAWAL: "Withdrawal",
};

const ACCEPT_LABELS: Record<string, string> = {
  REJECTION: "Mark as rejected",
  OFFER: "Mark as offer",
  WITHDRAWAL: "Mark as withdrawn",
};

/** Accepts Gemini's reply as pasted: a JSON array or {"messages": [...]}, with or without a code fence. */
export function parseMailPaste(text: string): MailImportRequest {
  const start = text.search(/[[{]/);
  const end = Math.max(text.lastIndexOf("]"), text.lastIndexOf("}"));
  if (start < 0 || end <= start) throw new Error("No JSON found. Paste the block exactly as Gemini produced it.");
  let parsed: unknown;
  try { parsed = JSON.parse(text.slice(start, end + 1)); }
  catch { throw new Error("That JSON is incomplete. Copy the whole block and paste again."); }
  const messages = Array.isArray(parsed) ? parsed : (parsed as { messages?: unknown })?.messages;
  if (!Array.isArray(messages) || !messages.length) throw new Error("No emails found in the pasted text.");
  return { messages } as MailImportRequest;
}

function day(value: string): string {
  return new Intl.DateTimeFormat("en", { month: "short", day: "numeric", year: "numeric" }).format(new Date(value));
}

export function MailProposalCard({ proposal, applications, pending, onLink, onDecide }: {
  proposal: MailProposal;
  applications: MailProposalList["applications"];
  pending: boolean;
  onLink: (applicationId: string | null) => void;
  onDecide: (action: "accept" | "ignore") => void;
}) {
  const open = proposal.status === "PENDING";
  const choices = proposal.candidates.length > 1 && !proposal.application_id ? proposal.candidates : applications;
  return (
    <article className="application-card">
      <header>
        <div>
          <h2>{EVENT_LABELS[proposal.event_type] ?? proposal.event_type}</h2>
          <p className="muted">{proposal.subject ?? "No subject"} · {proposal.sender_domain ?? "unknown sender"} · {day(proposal.received_at)}</p>
        </div>
        <p className="application-status" data-status={open ? "INTERVIEW" : proposal.status === "IGNORED" ? "WITHDRAWN" : "OFFER"}>
          {open ? "Needs your review" : proposal.status === "IGNORED" ? "Ignored" : proposal.status === "AUTO_APPLIED" ? "Recorded automatically" : "Accepted"}
        </p>
      </header>
      {proposal.evidence_excerpt ? <p className="review-system-draft">“{proposal.evidence_excerpt}”</p> : null}
      <dl>
        <div><dt>Suggested action</dt><dd>{proposal.suggested_action}</dd></div>
        <div><dt>Why</dt><dd>{proposal.classification_reason}</dd></div>
        <div><dt>Application</dt><dd>{proposal.application ? `${proposal.application.job_title} · ${proposal.application.company_name}` : "Not linked yet"} <span className="muted">— {proposal.match_reason}</span></dd></div>
        {proposal.outcome_note ? <div><dt>Result</dt><dd>{proposal.outcome_note}</dd></div> : null}
      </dl>
      {open ? (
        <div className="application-actions">
          <label>
            This email is about
            <select aria-label={"Application for " + (proposal.subject ?? "this email")} value={proposal.application_id ?? ""} disabled={pending} onChange={(event) => onLink(event.currentTarget.value || null)}>
              <option value="">Choose an application</option>
              {choices.map((option) => <option key={option.id} value={option.id}>{option.job_title} · {option.company_name}</option>)}
            </select>
          </label>
          <button className="primary" type="button" disabled={pending || !proposal.application_id} onClick={() => onDecide("accept")}>{pending ? "Saving…" : ACCEPT_LABELS[proposal.event_type] ?? "Record this update"}</button>
          <button className="secondary" type="button" disabled={pending} onClick={() => onDecide("ignore")}>Ignore this email</button>
        </div>
      ) : null}
    </article>
  );
}

export function importSummary(result: MailImportResult): string {
  const parts = [`${result.new_events} new email${result.new_events === 1 ? "" : "s"} read`];
  if (result.needs_review) parts.push(`${result.needs_review} need${result.needs_review === 1 ? "s" : ""} your review`);
  if (result.auto_applied) parts.push(`${result.auto_applied} recorded automatically`);
  if (result.duplicates) parts.push(`${result.duplicates} already imported`);
  if (result.not_recruiting) parts.push(`${result.not_recruiting} not about applications`);
  return parts.join(" · ") + ".";
}

export function MailInbox({ onUnauthorized }: { onUnauthorized: () => void }) {
  const [data, setData] = useState<MailProposalList | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);

  function handleError(reason: unknown) {
    setSuccess("");
    setError(reason instanceof ApiError ? authErrorMessage(reason) : reason instanceof Error ? reason.message : "Something went wrong.");
    if (reason instanceof ApiError && reason.status === 401) onUnauthorized();
  }

  useEffect(() => {
    let active = true;
    apiClient.listMailProposals().then((next) => { if (active) setData(next); }).catch((reason) => { if (active) handleError(reason); });
    return () => { active = false; };
  }, [attempt]);

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setError("");
    setSuccess("");
    try {
      setSuccess(await action());
      setAttempt((value) => value + 1);
    } catch (reason) {
      handleError(reason);
    } finally {
      setBusy(false);
    }
  }

  const open = data?.proposals.filter((proposal) => proposal.status === "PENDING") ?? [];
  const decided = data?.proposals.filter((proposal) => proposal.status !== "PENDING") ?? [];
  return (
    <section className="mail-inbox" aria-labelledby="mail-inbox-title">
      <section className="auth-card dashboard-card automation-settings">
        <h2 id="mail-inbox-title">Email updates</h2>
        <p className="muted">Employer emails are read for you every morning. When one changes an application (interview, offer, rejection), it shows up here to confirm.</p>
        {error ? <p role="alert" className="auth-error">{error}</p> : null}
        {success ? <p role="status" className="application-saved">{success}</p> : null}
      </section>
      {data === null ? (error ? null : <LoadingState label="Loading email updates…" />) : (
        <>
          {open.length ? (
            <section className="applications-list">
              {open.map((proposal) => (
                <MailProposalCard
                  key={proposal.id}
                  proposal={proposal}
                  applications={data.applications}
                  pending={busy}
                  onLink={(applicationId) => void run(async () => { await apiClient.linkMailProposal(proposal.id, applicationId); return "Application link updated."; })}
                  onDecide={(action) => void run(async () => (await apiClient.decideMailProposal(proposal.id, action)).outcome_note ?? (action === "ignore" ? "Email ignored." : "Update accepted."))}
                />
              ))}
            </section>
          ) : <p className="muted">No email updates are waiting for you.</p>}
          {decided.length ? (
            <details className="application-disclosure">
              <summary>Earlier email updates ({decided.length})</summary>
              <section className="applications-list">
                {decided.map((proposal) => <MailProposalCard key={proposal.id} proposal={proposal} applications={data.applications} pending onLink={() => {}} onDecide={() => {}} />)}
              </section>
            </details>
          ) : null}
        </>
      )}
    </section>
  );
}
