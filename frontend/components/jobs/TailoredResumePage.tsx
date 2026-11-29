"use client";
import { PageHeader } from "../ui/PageHeader";
import { LoadingState } from "../ui/LoadingState";

import Link from "next/link";
import { useEffect, useState } from "react";

import {
  ApiError,
  apiClient,
  authErrorMessage,
  type ResumeVersion,
  type TailoredResumeRevision,
  type TailoredResumeRun,
} from "../../lib/api/client";
import { useAuth } from "../auth/AuthProvider";
import { RoleAnalysisNav } from "./RoleAnalysisNav";

type ResumeChoice = { resumeId: string; resumeTitle: string; version: ResumeVersion };
type Check = TailoredResumeRevision["report"]["parseability"]["pdf"]["checks"][number];
type Change = TailoredResumeRevision["changes"][number];

const CHECK_LABELS: Record<string, string> = {
  parser_round_trip: "File opens in the resume parser",
  text_layer: "Real, selectable text",
  character_integrity: "No garbled characters",
  content_round_trip: "All content extracted",
  reading_order: "Reading order preserved",
  section_headings: "Section headings recognized in order",
  bullet_completeness: "Bullets land in the right section",
  contact_fields: "Name and contact details extracted",
  file_size: "File size within upload limit",
  page_count: "Page limit",
  font_transliteration: "Characters replaced for the standard font",
};

const COVERAGE_LABELS: Record<string, string> = {
  SHOWN: "Shown, backed by your records",
  AVAILABLE_NOT_SHOWN: "Recorded, but not shown",
  NO_RECORDED_EVIDENCE: "No recorded evidence — not added",
};

const STOP_REASONS: Record<string, string> = {
  MAX_REVISIONS: "Stopped at the three-revision limit.",
  NO_SUPPORTED_GAPS: "Stopped: no recorded evidence was left to surface.",
  NO_FURTHER_VALIDATED_IMPROVEMENT: "Stopped: another revision would not improve coverage without hurting parseability.",
  HARD_BLOCKER: "Stopped: a parse check failed that evidence changes cannot fix.",
};

function selectedVersionFromLocation(): string | null {
  if (typeof window === "undefined") return null;
  const values = new URLSearchParams(window.location.search).getAll("resume_version_id");
  return values.length === 1 && values[0] ? values[0] : null;
}

function bulletOrigin(origin: string): string {
  if (origin === "REWORDED") return "Reworded from your record";
  if (origin === "FALLBACK_VERBATIM") return "Your original wording (a rewrite was rejected)";
  return "Your original wording";
}

function CheckList({ title, checks }: { title: string; checks: Check[] }) {
  return (
    <div className="tailor-checks">
      <h3>{title}</h3>
      <ul>
        {checks.map((check) => (
          <li key={check.id}>
            <span className={`tailor-check tailor-check-${check.status}`}>{check.status.toUpperCase()}</span>{" "}
            {CHECK_LABELS[check.id] ?? check.id}
          </li>
        ))}
      </ul>
    </div>
  );
}

function ChangeItem({ change }: { change: Change }) {
  if (change.kind === "OMITTED") {
    return <li>{change.count} recorded statement{change.count === 1 ? " was" : "s were"} left out to keep the page focused.</li>;
  }
  if (change.kind === "TRIMMED_FOR_PAGE_LIMIT") return <li>Removed to fit the page limit: {change.detail}</li>;
  if (change.kind === "SKILL_PROMOTED") return <li>Moved a recorded skill earlier in the skills list.</li>;
  const label = change.kind === "REWORDED" ? "Reworded"
    : change.kind === "REWRITE_REJECTED" ? "Rewrite rejected — your original wording was kept"
      : change.kind === "PROPOSAL_REJECTED" ? "Suggestion rejected"
        : change.kind === "SURFACED" ? "Added from your records"
          : change.kind === "REMOVED" ? "Removed in this revision" : change.kind;
  return (
    <li className="tailor-change">
      <p><strong>{label}</strong></p>
      {change.before?.length ? <p className="tailor-before">Before: {change.before.join(" / ")}</p> : null}
      {change.text && <p className="tailor-after">{change.kind === "REMOVED" ? "Text" : "Now"}: {change.text}</p>}
      {change.violations?.length ? <p className="muted">Why: {change.violations.join(", ")}</p> : null}
    </li>
  );
}

export function TailoredResumeContent({
  run,
  revisionId,
  onSelectRevision,
  onQueue,
  queueBusy = false,
  queueMessage = "",
}: {
  run: TailoredResumeRun;
  revisionId: string | null;
  onSelectRevision: (id: string) => void;
  onQueue?: (revisionId: string) => void;
  queueBusy?: boolean;
  queueMessage?: string;
}) {
  const revisions = run.revisions;
  const revision = revisions.find((item) => item.id === revisionId) ?? revisions[revisions.length - 1];
  const report = revision.report;
  const ready = run.status === "READY";
  return (
    <>
      <section className="auth-card dashboard-card tailor-introduction">
        <PageHeader title="Tailored Resume" />
        <p className="fit-job">{run.job_title}{run.company_name ? ` · ${run.company_name}` : ""}</p>
        <p className={ready ? "review-status review-finalized-status" : "review-status"}>
          <strong>{ready ? "Ready to download" : "Blocked — a parse check failed"}</strong>
        </p>
        <p className="muted">{report.proxy_notice}</p>
        <p className="muted">
          {run.source_resume_unchanged ? "Your original resume version is unchanged." : "Your original resume file could not be verified."}{" "}
          Every statement comes from your recorded facts; nothing was added from the job posting.
        </p>
        <p className="muted">{STOP_REASONS[run.stop_reason] ?? run.stop_reason} Generated by {run.provider}{run.provider_model ? ` (${run.provider_model})` : ""}.{run.provider_fallback_reason ? " The configured model was unavailable, so recorded facts were selected without rewording." : ""}</p>
        {revisions.length > 1 && (
          <div className="form-actions" role="group" aria-label="Choose a revision">
            {revisions.map((item) => (
              <button
                key={item.id}
                type="button"
                className={item.id === revision.id ? undefined : "secondary"}
                aria-pressed={item.id === revision.id}
                onClick={() => onSelectRevision(item.id)}
              >Revision {item.revision_number}</button>
            ))}
          </div>
        )}
        <div className="form-actions">
          <a className="secondary" href={apiClient.tailoredResumeFileUrl(revision.id, "pdf")}>Download PDF</a>
          <a className="secondary" href={apiClient.tailoredResumeFileUrl(revision.id, "docx")}>Download DOCX</a>
        </div>
        {onQueue && ready ? (
          <div className="form-actions">
            <button type="button" className="secondary" disabled={queueBusy} onClick={() => onQueue(revision.id)}>{queueBusy ? "Adding…" : "Add to automation queue"}</button>
            {queueMessage ? <span role="status">{queueMessage} <Link href="/automation">Open Automation</Link></span> : null}
          </div>
        ) : null}
      </section>

      <section className="auth-card dashboard-card tailor-report">
        <h2>Local parse check</h2>
        <p className="tailor-scores">
          <span><strong>Parseability</strong> {report.parseability.score}/100</span>
          <span><strong>Format</strong> {report.format.score}/100</span>
          <span><strong>Requirement coverage</strong> {report.coverage.score === null ? "—" : `${report.coverage.score}/100`}</span>
        </p>
        <div className="tailor-check-grid">
          <CheckList title="PDF" checks={report.parseability.pdf.checks} />
          <CheckList title="DOCX" checks={report.parseability.docx.checks} />
        </div>
      </section>

      <section className="auth-card dashboard-card tailor-coverage">
        <h2>Job requirements</h2>
        <p className="muted">{report.coverage.note}</p>
        <ul>
          {report.coverage.requirements.map((item) => (
            <li key={item.name}>
              <strong>{item.name}</strong> <span className="muted">· {item.importance}</span> —{" "}
              <span className={`tailor-coverage-${item.status.toLowerCase()}`}>{COVERAGE_LABELS[item.status]}</span>
            </li>
          ))}
        </ul>
        <h3>Eligibility</h3>
        <p className="muted">{report.eligibility.note}</p>
        {report.eligibility.requirements.length ? (
          <ul>{report.eligibility.requirements.map((item) => <li key={item}>{item}</li>)}</ul>
        ) : null}
      </section>

      <section className="auth-card dashboard-card tailor-changes">
        <h2>What changed from your records</h2>
        {revision.changes.length ? <ul>{revision.changes.map((change, index) => <ChangeItem key={`${change.kind}-${index}`} change={change} />)}</ul>
          : <p className="muted">Every statement uses your original wording.</p>}
      </section>

      <section className="auth-card dashboard-card tailor-document">
        <h2>Resume content</h2>
        <p><strong>{revision.document.name}</strong></p>
        {revision.document.contacts?.length ? <p className="muted">{revision.document.contacts.map((contact) => contact.text).join(" | ")}</p> : null}
        {revision.document.sections?.map((section) => (
          <div key={section.kind} className="tailor-section">
            <h3>{section.heading}</h3>
            {section.entries?.map((entry) => (
              <div key={entry.group_id} className="tailor-entry">
                <p><strong>{entry.title}{entry.organization ? ` — ${entry.organization}` : ""}</strong></p>
                {[entry.location, entry.dates].some(Boolean) && <p className="muted">{[entry.location, entry.dates].filter(Boolean).join(" | ")}</p>}
                {entry.technologies?.length ? <p className="muted">Technologies: {entry.technologies.join(", ")}</p> : null}
                <ul>
                  {entry.bullets?.map((bullet) => (
                    <li key={bullet.fact_ids.join("|")}>
                      {bullet.text} <span className="muted">({bulletOrigin(bullet.origin)})</span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            {section.skills?.length ? <p>{section.skills.map((skill) => skill.name).join(", ")}</p> : null}
          </div>
        ))}
      </section>
    </>
  );
}

export function TailoredResumePage({ jobId }: { jobId: string }) {
  const { user, error: sessionError, refresh } = useAuth();
  const [choices, setChoices] = useState<ResumeChoice[] | null>(null);
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(selectedVersionFromLocation);
  const [run, setRun] = useState<TailoredResumeRun | null>(null);
  const [runMissing, setRunMissing] = useState(false);
  const [revisionId, setRevisionId] = useState<string | null>(null);
  const [choicesError, setChoicesError] = useState("");
  const [runError, setRunError] = useState("");
  const [choicesAttempt, setChoicesAttempt] = useState(0);
  const [runAttempt, setRunAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [queueBusy, setQueueBusy] = useState(false);
  const [queueMessage, setQueueMessage] = useState("");

  async function addToQueue(tailoredRevisionId: string) {
    setQueueBusy(true);
    setRunError("");
    setQueueMessage("");
    try {
      const queued = await apiClient.queueAutomation(jobId, "DRY_RUN", tailoredRevisionId);
      setQueueMessage(queued.mode === "PREPARE_ONLY" ? "Added to Automation. Your resume and answers are ready; you submit this one yourself." : "Added to Automation. Nothing is submitted without your approval.");
    } catch (reason) {
      handleError(reason, setRunError);
    } finally {
      setQueueBusy(false);
    }
  }

  function handleError(reason: unknown, setter: (message: string) => void) {
    setter(authErrorMessage(reason));
    if (reason instanceof ApiError && reason.status === 401) void refresh().catch(() => {});
  }

  useEffect(() => {
    setChoices(null);
    setChoicesError("");
    if (!user) return;
    let active = true;
    apiClient.listResumes()
      .then(async (resumes) => {
        const versions = await Promise.all(resumes.map(async (resume) => ({
          resume,
          versions: await apiClient.listResumeVersions(resume.id),
        })));
        if (!active) return;
        setChoices(versions.flatMap(({ resume, versions: versionList }) => versionList.map((version) => ({
          resumeId: resume.id,
          resumeTitle: resume.title,
          version,
        }))));
      })
      .catch((reason) => {
        if (active) handleError(reason, setChoicesError);
      });
    return () => { active = false; };
  }, [choicesAttempt, refresh, user]);

  useEffect(() => {
    if (!choices?.length) return;
    setSelectedVersionId((current) => choices.some((choice) => choice.version.id === current)
      ? current : choices[0].version.id);
  }, [choices]);

  useEffect(() => {
    if (typeof window === "undefined" || !selectedVersionId) return;
    const url = new URL(window.location.href);
    url.searchParams.set("resume_version_id", selectedVersionId);
    window.history.replaceState(null, "", url.pathname + url.search);
  }, [selectedVersionId]);

  useEffect(() => {
    setRun(null);
    setRunMissing(false);
    setRunError("");
    setRevisionId(null);
    if (!user || !selectedVersionId) return;
    let active = true;
    apiClient.listTailoredResumes(jobId, selectedVersionId)
      .then(async (runs) => {
        if (!active) return;
        if (!runs.length) { setRunMissing(true); return; }
        const latest = await apiClient.getTailoredResume(runs[0].id);
        if (active) setRun(latest);
      })
      .catch((reason) => { if (active) handleError(reason, setRunError); });
    return () => { active = false; };
  }, [jobId, refresh, runAttempt, selectedVersionId, user]);

  async function generate() {
    if (!selectedVersionId) return;
    setBusy(true);
    setRunError("");
    try {
      setRun(await apiClient.createTailoredResume(jobId, selectedVersionId));
      setRunMissing(false);
      setRevisionId(null);
    } catch (reason) {
      handleError(reason, setRunError);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-shell dashboard-shell review-shell">
      <Link href="/jobs" className="brand">StudentSuccessful</Link>
      <p className="fit-back"><Link href={`/jobs/${encodeURIComponent(jobId)}/resume-draft`}>Back to Resume Tailoring</Link></p>
      {user && <RoleAnalysisNav jobId={jobId} selected="tailor" versionId={selectedVersionId} />}
      {sessionError ? <p role="alert" className="auth-error">{sessionError}</p>
        : user === undefined ? <LoadingState label="Checking your session…" />
          : user === null ? <p>Please <Link href="/login">Login</Link> to create a tailored resume.</p>
            : choicesError ? <section className="auth-card dashboard-card"><p role="alert" className="auth-error">Could not load resume versions. {choicesError}</p><button className="secondary" onClick={() => setChoicesAttempt((value) => value + 1)}>Retry resume versions</button></section>
              : choices === null ? <LoadingState label="Loading resume versions…" />
                : choices.length === 0 ? <section className="auth-card dashboard-card"><PageHeader title="Tailored Resume" /><p className="muted">Upload a resume version before creating a tailored resume.</p><Link className="secondary" href="/resumes">Manage resumes</Link></section>
                  : <>
                    <section className="auth-card dashboard-card review-selector">
                      <label htmlFor="tailor-resume-version-select">Choose a resume version</label>
                      <select id="tailor-resume-version-select" value={selectedVersionId ?? ""} onChange={(event) => setSelectedVersionId(event.target.value || null)}>
                        {choices.map((choice) => <option key={choice.version.id} value={choice.version.id}>{choice.resumeTitle} — version {choice.version.version_number}</option>)}
                      </select>
                    </section>
                    {runError && <section className="auth-card dashboard-card"><p role="alert" className="auth-error">{runError}</p><button className="secondary" disabled={busy} onClick={() => setRunAttempt((value) => value + 1)}>Reload tailored resume</button></section>}
                    {busy ? <LoadingState label="Generating and checking your tailored resume…" />
                      : run ? <TailoredResumeContent run={run} revisionId={revisionId} onSelectRevision={setRevisionId} onQueue={(id) => void addToQueue(id)} queueBusy={queueBusy} queueMessage={queueMessage} />
                        : runMissing ? <section className="auth-card dashboard-card review-start"><PageHeader title="Tailored Resume" /><p>Create a one-page PDF and DOCX for this job from your recorded facts.</p><p className="muted">Your original resume version stays unchanged. Requirements without recorded evidence are listed, never added.</p><button type="button" className="primary" disabled={busy} onClick={() => void generate()}>Generate tailored resume</button></section>
                          : !runError && <LoadingState label="Loading tailored resumes…" />}
                  </>}
    </main>
  );
}
