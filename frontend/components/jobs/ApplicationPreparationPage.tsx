"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  apiClient,
  authErrorMessage,
  type ApplicationDraft,
  type ApplicationPackageImport,
  type ResumeVersion,
} from "../../lib/api/client";
import { useAuth } from "../auth/AuthProvider";
import { LoadingState } from "../ui/LoadingState";
import { PageHeader } from "../ui/PageHeader";
import { RoleAnalysisNav } from "./RoleAnalysisNav";

type Choice = { resumeTitle: string; version: ResumeVersion };
type Answer = ApplicationDraft["answers"][number];

export const ANSWER_STATUS_LABELS: Record<Answer["status"], string> = {
  READY: "Your saved answer",
  SUGGESTED: "Suggested from your facts — review it",
  NEEDS_HUMAN: "Needs your answer",
};

export function parseExtraQuestions(text: string): string[] {
  return text.split("\n").map((line) => line.trim()).filter(Boolean).slice(0, 20);
}

export function DraftView({ draft }: { draft: ApplicationDraft }) {
  const needsHuman = draft.answers.filter((answer) => answer.status === "NEEDS_HUMAN");
  return (
    <>
      <section className="auth-card dashboard-card">
        <h2>{draft.readiness === "READY_FOR_REVIEW" ? "Ready for your review" : "Needs your input before it can be used"}</h2>
        <p className="muted">
          {draft.imported_from ? `Imported package prepared by ${draft.imported_from}, checked against your facts. Review every line before using it.`
            : draft.source === "AGENT" ? "Wording proposed by your authorized agent and checked against your facts." : "Built only from your recorded facts."}
          {!draft.is_current ? " Your facts or the job posting changed since this draft — prepare a new one." : ""}
          {draft.already_applied ? " You already have an application for this job in your tracker." : ""}
        </p>
        {draft.missing.length ? (
          <>
            <h3>Missing information</h3>
            <ul>{draft.missing.map((item) => <li key={item.field}><strong>{item.field.replace(/^answer:/, "")}</strong> — {item.reason}</li>)}</ul>
          </>
        ) : null}
        {draft.guard_violations.length ? <p className="muted">{draft.guard_violations.length} agent suggestion(s) were rejected because they were not supported by your facts.</p> : null}
      </section>

      <section className="auth-card dashboard-card">
        <h2>Cover letter</h2>
        {draft.cover_letter_status === "NEEDS_HUMAN" ? (
          <p className="auth-error" role="status">None of your recorded experience matches this posting, so a letter would be generic. Write this one yourself, or add the relevant experience to your profile first.</p>
        ) : (
          <>
            {draft.cover_letter.map((paragraph, index) => <p key={index}>{paragraph.text}</p>)}
            <div className="application-actions">
              <a className="secondary" href={apiClient.coverLetterUrl(draft.id, "docx")}>Download DOCX</a>
              <a className="secondary" href={apiClient.coverLetterUrl(draft.id, "pdf")}>Download PDF</a>
            </div>
          </>
        )}
      </section>

      <section className="auth-card dashboard-card">
        <h2>Application answers</h2>
        <p className="muted">{needsHuman.length ? `${needsHuman.length} question(s) need your own answer. Legal and sponsorship questions are only ever answered from your saved, approved answers.` : "Every question has an answer. Review each before you use it."}</p>
        <dl>
          {draft.answers.map((answer) => (
            <div key={answer.key}>
              <dt>{answer.question} <span className="muted">— {ANSWER_STATUS_LABELS[answer.status]}</span></dt>
              <dd>{answer.answer ?? <em>{answer.reason ?? "Needs your answer"}</em>}</dd>
            </div>
          ))}
        </dl>
      </section>
    </>
  );
}

/** Why a draft cannot go to the queue yet, or null when it can. */
export function queueBlocker(draft: ApplicationDraft): string | null {
  if (draft.already_applied) return "This job is already in your applications.";
  if (!draft.is_current) return "Your facts or the job changed; prepare a new draft first.";
  if (draft.cover_letter_status === "NEEDS_HUMAN") return "The cover letter needs your own writing before it can be attached.";
  return null;
}

export function QueuePackage({ draft, busy, queuedId, onQueue }: {
  draft: ApplicationDraft; busy: boolean; queuedId: string | null; onQueue: () => void;
}) {
  const blocker = queueBlocker(draft);
  return (
    <section className="auth-card dashboard-card" aria-labelledby="queue-package-heading">
      <h2 id="queue-package-heading">Let the worker fill the form</h2>
      <p className="muted">
        Your worker fills the employer's form with your tailored resume and this cover letter, then stops.
        Nothing is submitted until you check it and approve.
      </p>
      {draft.readiness === "NEEDS_HUMAN" ? <p className="muted">Unanswered questions stay open in the queue for you to answer there.</p> : null}
      {queuedId ? <Link className="primary" href="/automation">Open Automation</Link>
        : blocker ? <p className="muted">{blocker}</p>
          : <button className="primary" type="button" disabled={busy} onClick={onQueue}>{busy ? "Adding…" : "Add to Automation"}</button>}
    </section>
  );
}

export const EXPORT_SECTIONS: { key: string; label: string; checked: boolean }[] = [
  { key: "education", label: "Education", checked: true },
  { key: "employment", label: "Work experience", checked: true },
  { key: "projects", label: "Projects", checked: true },
  { key: "skills", label: "Skills", checked: true },
  { key: "identity", label: "Name and profile links", checked: false },
  { key: "resume_evidence", label: "Details parsed from your resume file", checked: false },
];

/** Parse an uploaded package; refuse anything that is not an ss-application-package-v1 for this job. */
export function parsePackage(text: string, jobId: string): ApplicationPackageImport | string {
  let data: unknown;
  try { data = JSON.parse(text); } catch { return "This file is not valid JSON."; }
  if (!data || typeof data !== "object") return "This file is not an application package.";
  const record = data as Record<string, unknown>;
  if (record.format !== "ss-application-package-v1") return "This file is not an ss-application-package-v1 package.";
  if (record.job_id !== jobId) return "This package was prepared for a different job.";
  return record as unknown as ApplicationPackageImport;
}

export function ExternalPreparation({ jobId, versionId, busy, onImport }: {
  jobId: string; versionId: string | null; busy: boolean; onImport: (file: File) => void;
}) {
  const [sections, setSections] = useState(() => EXPORT_SECTIONS.filter((s) => s.checked).map((s) => s.key));
  const href = versionId && sections.length ? apiClient.preparationRequestUrl(jobId, versionId, sections) : null;
  return (
    <section className="auth-card dashboard-card" aria-labelledby="external-prep-heading">
      <h2 id="external-prep-heading">Prepare with an outside agent</h2>
      <p className="muted">
        Download a request file with this job and only the facts you choose, give it to Claude, ChatGPT or Gemini
        on your own computer, then import the package it returns. Contact details and saved answers are never included.
        Imported text is checked against your facts, and anything unsupported is dropped.
      </p>
      <fieldset>
        <legend>Facts to include</legend>
        {EXPORT_SECTIONS.map((section) => (
          <label key={section.key} className="automation-save-answer">
            <input type="checkbox" checked={sections.includes(section.key)} disabled={busy}
              onChange={(event) => setSections((current) => event.currentTarget.checked
                ? [...current, section.key] : current.filter((key) => key !== section.key))} />
            {section.label}
          </label>
        ))}
      </fieldset>
      {href ? <a className="secondary" href={href} download>Download preparation request</a>
        : <p className="muted">Choose a resume version and at least one kind of fact.</p>}
      <label htmlFor="import-package">Import a prepared package (.json)</label>
      <input id="import-package" type="file" accept="application/json,.json" disabled={busy}
        onChange={(event) => { const file = event.currentTarget.files?.[0]; if (file) onImport(file); event.currentTarget.value = ""; }} />
    </section>
  );
}

export function ApplicationPreparationPage({ jobId }: { jobId: string }) {
  const { user, error: sessionError, refresh } = useAuth();
  const [choices, setChoices] = useState<Choice[] | null>(null);
  const [versionId, setVersionId] = useState<string | null>(null);
  const [questions, setQuestions] = useState("");
  const [draft, setDraft] = useState<ApplicationDraft | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [queuedId, setQueuedId] = useState<string | null>(null);

  const handleError = useCallback((reason: unknown) => {
    setError(reason instanceof ApiError && reason.status === 404 ? "This job is not available as a verified listing, or the resume version was removed." : authErrorMessage(reason));
    if (reason instanceof ApiError && reason.status === 401) void refresh().catch(() => {});
  }, [refresh]);

  useEffect(() => {
    if (!user) return;
    let active = true;
    setError("");
    Promise.all([
      apiClient.listResumes().then((resumes) => Promise.all(resumes.map(async (resume) => (
        (await apiClient.listResumeVersions(resume.id)).map((version) => ({ resumeTitle: resume.title, version }))
      )))),
      apiClient.listJobApplicationDrafts(jobId),
    ])
      .then(async ([nested, drafts]) => {
        if (!active) return;
        const flat = nested.flat();
        setChoices(flat);
        setVersionId((current) => current ?? drafts[0]?.resume_version_id ?? flat[0]?.version.id ?? null);
        if (drafts[0]) {
          const latest = await apiClient.getApplicationDraft(drafts[0].id);
          if (active) setDraft(latest);
        }
      })
      .catch((reason) => { if (active) handleError(reason); });
    return () => { active = false; };
  }, [attempt, handleError, jobId, user]);

  async function prepare() {
    if (!versionId) return;
    setBusy(true);
    setError("");
    try {
      setDraft(await apiClient.prepareApplicationDraft(jobId, versionId, parseExtraQuestions(questions)));
    } catch (reason) { handleError(reason); } finally { setBusy(false); }
  }

  async function importPackage(file: File) {
    setError("");
    if (file.size > 200_000) { setError("This file is too large to be an application package."); return; }
    const parsed = parsePackage(await file.text(), jobId);
    if (typeof parsed === "string") { setError(parsed); return; }
    setBusy(true);
    try {
      setDraft(await apiClient.importApplicationPackage(jobId, parsed));
    } catch (reason) {
      setError(reason instanceof ApiError && reason.status === 409
        ? "The job or your facts changed since this request was downloaded. Download a new request and prepare again."
        : authErrorMessage(reason));
    } finally { setBusy(false); }
  }

  async function queuePackage() {
    if (!draft) return;
    setBusy(true);
    setError("");
    try {
      setQueuedId((await apiClient.queueAutomation(jobId, "DRY_RUN", undefined, draft.id)).id);
    } catch (reason) {
      setError(reason instanceof ApiError && reason.status === 409 ? reason.message : authErrorMessage(reason));
    } finally { setBusy(false); }
  }

  return (
    <main className="auth-shell dashboard-shell review-shell">
      <Link href="/jobs" className="brand">StudentSuccessful</Link>
      <p className="fit-back"><Link href={`/jobs/${encodeURIComponent(jobId)}`}>Back to job</Link></p>
      {user && <RoleAnalysisNav jobId={jobId} selected="prepare" versionId={versionId} />}
      <PageHeader title="Application preparation" description="A cover letter and answers built only from your recorded facts. Nothing is sent to the employer from this page." />
      {sessionError ? <p role="alert" className="auth-error">{sessionError}</p>
        : user === undefined ? <LoadingState label="Checking your session…" />
          : user === null ? <p>Please <Link href="/login">Login</Link> to prepare applications.</p>
            : choices === null ? (error ? <section className="auth-card dashboard-card"><p role="alert" className="auth-error">{error}</p><button className="secondary" type="button" onClick={() => setAttempt((value) => value + 1)}>Retry</button></section> : <LoadingState label="Loading your resumes…" />)
              : choices.length === 0 ? <section className="auth-card dashboard-card"><p className="muted">Upload a resume version first; drafts quote your own resume and profile facts.</p><Link className="secondary" href="/resumes">Manage resumes</Link></section>
                : (
                  <>
                    <form className="auth-card dashboard-card review-selector" onSubmit={(event) => { event.preventDefault(); void prepare(); }}>
                      <label htmlFor="prepare-resume-version">Resume version to draw facts from</label>
                      <select id="prepare-resume-version" value={versionId ?? ""} onChange={(event) => setVersionId(event.currentTarget.value || null)}>
                        {choices.map((choice) => <option key={choice.version.id} value={choice.version.id}>{choice.resumeTitle} — version {choice.version.version_number}</option>)}
                      </select>
                      <label htmlFor="prepare-questions">Employer questions (optional, one per line)</label>
                      <textarea id="prepare-questions" rows={3} maxLength={6000} value={questions} onChange={(event) => setQuestions(event.currentTarget.value)} />
                      {error ? <p role="alert" className="auth-error">{error}</p> : null}
                      <button className="primary" type="submit" disabled={busy || !versionId}>{busy ? "Preparing…" : draft ? "Prepare again" : "Prepare application"}</button>
                    </form>
                    {draft ? <DraftView draft={draft} /> : <p className="muted">No draft yet for this job.</p>}
                    <ExternalPreparation jobId={jobId} versionId={versionId} busy={busy} onImport={(file) => void importPackage(file)} />
                    <section className="auth-card dashboard-card">
                      <h2>Tailored resume</h2>
                      <p className="muted">The queue attaches your most recent ready tailored resume for this job. Create or refresh it first.</p>
                      <Link className="secondary" href={`/jobs/${encodeURIComponent(jobId)}/tailor${versionId ? `?resume_version_id=${encodeURIComponent(versionId)}` : ""}`}>Tailored resume</Link>
                    </section>
                    {draft ? <QueuePackage draft={draft} busy={busy} queuedId={queuedId} onQueue={() => void queuePackage()} /> : null}
                  </>
                )}
    </main>
  );
}
