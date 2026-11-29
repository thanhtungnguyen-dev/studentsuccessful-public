"use client";
import { LoadingState } from "../ui/LoadingState";

import Link from "next/link";
import { PageHeader } from "../ui/PageHeader";
import { CompanyLogo } from "../jobs/CompanyLogo";
import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  apiClient,
  authErrorMessage,
  type AnswerBankEntry,
  type AutomationJob,
  type AutomationJobSummary,
  type AutomationMode,
  type AutomationSettings,
} from "../../lib/api/client";
import { useAuth } from "../auth/AuthProvider";
import { safeApplicationUrl } from "../../lib/jobs/applicationUrl";
import { MailInbox } from "./MailInbox";
import { groupQueue } from "../../lib/automation/groups";
import { isDemoModeEnabled } from "../../lib/demo/config";

type Question = AutomationJob["questions"][number];
type Action = "start" | "pause" | "cancel" | "approve";

const STATUS_LABELS: Record<string, string> = {
  DISCOVERED: "Queued",
  ELIGIBILITY_REVIEW: "Eligibility review",
  TAILORING: "Tailoring resume",
  ATS_CHECKED: "Resume checked",
  READY_TO_APPLY: "Waiting for your worker",
  FILLING: "Filling the form",
  NEEDS_HUMAN: "Needs you",
  AWAITING_APPROVAL: "Awaiting your approval",
  SUBMITTING: "Submitting",
  SUBMISSION_UNVERIFIED: "Submission not confirmed",
  SUBMITTED_CONFIRMED: "Submitted — confirmed",
  FAILED: "Failed",
  SKIPPED: "Cancelled",
};

const RISK_LABELS: Record<string, string> = {
  LOW: "Standard",
  REVIEW: "Needs your answer",
  SENSITIVE: "Sensitive — only you answer",
};

export function automationStatusTone(status: string): string {
  if (status === "SUBMITTED_CONFIRMED") return "OFFER";
  if (["NEEDS_HUMAN", "AWAITING_APPROVAL", "SUBMISSION_UNVERIFIED", "FAILED"].includes(status)) return "INTERVIEW";
  if (status === "SKIPPED") return "WITHDRAWN";
  return "APPLIED";
}

export function availableActions(job: Pick<AutomationJobSummary, "status" | "mode">): Action[] {
  const actions: Action[] = [];
  if (job.status === "AWAITING_APPROVAL") actions.push("approve");
  if (["NEEDS_HUMAN", "AWAITING_APPROVAL", "FAILED"].includes(job.status) && job.mode !== "PREPARE_ONLY") actions.push("start");
  if (["READY_TO_APPLY", "AWAITING_APPROVAL", "FAILED"].includes(job.status)) actions.push("pause");
  if (!["SUBMITTING", "SUBMITTED_CONFIRMED", "SUBMISSION_UNVERIFIED", "SKIPPED", "FILLING"].includes(job.status)) actions.push("cancel");
  return actions;
}

function dateTime(value: string | null | undefined): string {
  if (!value) return "Not recorded";
  return new Intl.DateTimeFormat("en", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(new Date(value));
}

function QuestionRow({ question, locked, pending, onSave }: {
  question: Question;
  locked: boolean;
  pending: boolean;
  onSave: (value: string | null, saveToBank: boolean) => void;
}) {
  const [value, setValue] = useState(question.answer_value ?? "");
  const [save, setSave] = useState(false);
  useEffect(() => { setValue(question.answer_value ?? ""); }, [question.answer_value]);
  const inputId = `automation-answer-${question.id}`;
  const isFile = question.field_type === "file";
  const planned = question.answer_value ?? question.planned_value;
  return (
    <li className="automation-question" data-risk={question.risk_level}>
      <p><strong>{question.question_text}</strong>{question.required ? " (required)" : ""}</p>
      <p className="muted">{RISK_LABELS[question.risk_level]}{question.reason ? ` · ${question.reason}` : ""}</p>
      {isFile ? <p>{question.planned_source === "RESUME_FILE" ? "Your tailored resume PDF is uploaded here."
        : question.planned_source === "COVER_LETTER_FILE" ? "The cover letter PDF from your prepared application is uploaded here."
          : "Choose this file yourself."}</p>
        : locked ? <p>{planned ?? "Left unanswered"}</p>
          : (
            <>
              <label htmlFor={inputId}>Your answer</label>
              {question.options?.length ? (
                <select id={inputId} value={value} disabled={pending} onChange={(event) => setValue(event.currentTarget.value)}>
                  <option value="">Not answered</option>
                  {question.options.map((option) => <option key={option} value={option}>{option}</option>)}
                </select>
              ) : question.field_type === "textarea" ? (
                <textarea id={inputId} value={value} maxLength={10000} disabled={pending} onChange={(event) => setValue(event.currentTarget.value)} />
              ) : (
                <input id={inputId} value={value} maxLength={10000} disabled={pending} onChange={(event) => setValue(event.currentTarget.value)} />
              )}
              {!question.answer_value && question.planned_value ? <p className="muted">Will be filled with: {question.planned_value}</p> : null}
              <label className="automation-save-answer">
                <input type="checkbox" checked={save} disabled={pending} onChange={(event) => setSave(event.currentTarget.checked)} />
                Reuse this answer for the same question on other applications
              </label>
              <button className="secondary" type="button" disabled={pending || value === (question.answer_value ?? "")} onClick={() => onSave(value.trim() || null, save)}>
                Save answer
              </button>
            </>
          )}
    </li>
  );
}

function ManualConfirmation({ pending, onConfirm }: { pending: boolean; onConfirm: (note: string) => void }) {
  const [checked, setChecked] = useState(false);
  const [note, setNote] = useState("");
  return <details className="application-disclosure"><summary>I submitted this manually</summary>
    <label className="automation-save-answer"><input type="checkbox" checked={checked} disabled={pending} onChange={(event) => setChecked(event.currentTarget.checked)} />I submitted this exact job using the resume shown above.</label>
    <label>Confirmation note<input type="text" maxLength={500} value={note} disabled={pending} placeholder="Where you saw confirmation" onChange={(event) => setNote(event.currentTarget.value)} /></label>
    <button type="button" className="secondary" disabled={pending || !checked || note.trim().length < 5} onClick={() => onConfirm(note.trim())}>Record manual submission</button>
  </details>;
}

type PrimaryStep = "approve" | "finish" | "apply" | "retry" | null;

/** The one thing the owner should do next on this card. */
export function primaryStep(job: Pick<AutomationJobSummary, "status" | "mode" | "site_policy">): PrimaryStep {
  if (job.status === "AWAITING_APPROVAL") return "approve";
  if (job.mode === "PREPARE_ONLY" || job.site_policy !== "AUTOMATION_ALLOWED") return job.status === "SKIPPED" ? null : "apply";
  if (job.status === "NEEDS_HUMAN") return "finish";
  if (job.status === "FAILED") return "retry";
  return null;
}

export function nextStepText(job: Pick<AutomationJobSummary, "status" | "mode" | "site_policy" | "needs_answer_count">): string {
  switch (primaryStep(job)) {
    case "approve": return "Filled and checked. Approve to submit these exact answers.";
    case "apply": return job.site_policy === "PROHIBITED"
      ? "This site does not allow automated applications. Your resume and answers are ready: apply on the employer site."
      : "Your tailored resume and answers are ready. Apply on the employer site.";
    case "finish": return job.needs_answer_count
      ? `${job.needs_answer_count} question${job.needs_answer_count === 1 ? " needs" : "s need"} you. Your worker opens the form filled in; finish it and click Submit.`
      : "The site needs a person (sign-in or a bot check). Your worker opens the form filled in; finish it and click Submit.";
    case "retry": return "The last run did not finish. Try again.";
    default:
      return job.status === "SUBMITTED_CONFIRMED" ? "Submitted." : job.status === "SKIPPED" ? "Removed from the queue."
        : job.status === "FILLING" || job.status === "SUBMITTING" ? "Your worker is on it." : "Waiting for your worker.";
  }
}

export function AutomationJobCard({ summary, detail, pending, onOpen, onAction, onMode, onAnswer, onManualConfirm, onRefreshResume, onFinish }: {
  summary: AutomationJobSummary;
  onFinish?: () => void;
  detail: AutomationJob | null;
  pending: boolean;
  onOpen: () => void;
  onManualConfirm?: (revisionId: string, note: string) => void;
  onRefreshResume?: () => void;
  onAction: (action: Action) => void;
  onMode: (mode: AutomationMode) => void;
  onAnswer: (questionId: string, value: string | null, saveToBank: boolean) => void;
}) {
  const job = detail ?? summary;
  const [confirmed, setConfirmed] = useState(false);
  const apply = safeApplicationUrl(job.application_url);
  const locked = ["FILLING", "SUBMITTING", "SUBMITTED_CONFIRMED", "SUBMISSION_UNVERIFIED"].includes(job.status);
  const latest = detail?.attempts?.[detail.attempts.length - 1];
  const primary = primaryStep(job);
  const confirmation = latest?.confirmation as { quote?: string | null; receipt_id?: string | null; url?: string | null; observed_at?: string | null; confirmation_type?: string; manual_note?: string } | null | undefined;
  return (
    <article className="application-card">
      <header>
        <div className="application-identity">
          <CompanyLogo company={job.company_name} url={job.application_url} />
          <div>
            <h2>{job.job_title}</h2>
            <p className="muted">{job.company_name}</p>
          </div>
        </div>
        <p className="application-status" data-status={automationStatusTone(job.status)}>{STATUS_LABELS[job.status] ?? job.status}</p>
      </header>
      <p className="automation-reason">{nextStepText(job)}</p>
      {pending ? <p role="status" className="muted">Saving…</p> : null}
      {job.status === "AWAITING_APPROVAL" ? (
        <label className="automation-save-answer">
          <input type="checkbox" checked={confirmed} disabled={pending} onChange={(event) => setConfirmed(event.currentTarget.checked)} />
          I can legally work in Canada and I am available for this term
        </label>
      ) : null}
      <div className="application-actions">
        {primary === "approve" ? (
          <button className="primary" type="button" disabled={pending || !confirmed} onClick={() => onAction("approve")}>Approve and submit</button>
        ) : primary === "finish" ? (
          <button className="primary" type="button" disabled={pending} onClick={onFinish ?? (() => onAction("start"))}>Finish in my browser</button>
        ) : primary === "apply" && apply ? (
          <a className="primary" href={apply} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Apply on the employer site</a>
        ) : primary === "retry" ? (
          <button className="primary" type="button" disabled={pending} onClick={() => onAction("start")}>Try again</button>
        ) : null}
        {onManualConfirm && job.tailored_revision_id && ["NEEDS_HUMAN", "SUBMISSION_UNVERIFIED"].includes(job.status) ? <ManualConfirmation pending={pending} onConfirm={(note) => onManualConfirm(job.tailored_revision_id!, note)} /> : null}
      </div>
      {!locked && job.status !== "SKIPPED" ? (
        <details className="application-disclosure automation-more">
          <summary>More</summary>
          <div className="application-actions">
            {job.mode !== "PREPARE_ONLY" && job.site_policy === "AUTOMATION_ALLOWED" ? <button type="button" className="secondary" disabled={pending} onClick={() => onMode("PREPARE_ONLY")}>I'll apply myself</button> : null}
            <Link className="secondary" href={`/jobs/${encodeURIComponent(job.job_id)}/tailor`}>{job.tailored_revision_id ? "Review resume" : "Create tailored resume"}</Link>
            {onRefreshResume && job.tailored_revision_id ? <button type="button" className="secondary" disabled={pending} onClick={onRefreshResume}>Use newest resume</button> : null}
            {availableActions(job).includes("cancel") ? <button type="button" className="secondary" disabled={pending} onClick={() => onAction("cancel")}>Remove from queue</button> : null}
          </div>
        </details>
      ) : null}
      <details className="application-disclosure" onToggle={(event) => { if (event.currentTarget.open && !detail) onOpen(); }}>
        <summary>Details</summary>
        {job.status_reason ? <p className="muted">{job.status_reason}</p> : null}
        {!detail ? <LoadingState label="Loading application details…" /> : (
          <>
            {job.status === "SUBMITTED_CONFIRMED" && confirmation ? (
              <section className="automation-proof">
                <h3>{confirmation.confirmation_type === "USER_ATTESTATION" ? "Manual submission recorded" : "Proof of submission"}</h3>
                {confirmation.confirmation_type === "USER_ATTESTATION" ? <p>Your confirmation: {confirmation.manual_note}</p> : <p>Confirmed {dateTime(confirmation.observed_at)}{confirmation.receipt_id ? ` · receipt ${confirmation.receipt_id}` : ""}</p>}
                {confirmation.quote ? <p className="muted">The page said: “{confirmation.quote}”</p> : null}
              </section>
            ) : null}
            {job.status === "SUBMISSION_UNVERIFIED" ? (
              <section className="automation-proof">
                <h3>Submission not confirmed</h3>
                <p>No confirmation was seen, so this is not counted as applied and will not be retried. Check the employer site or your email.</p>
              </section>
            ) : null}
            {latest && latest.screenshot_count > 0 ? (
              <p>{Array.from({ length: latest.screenshot_count }, (_, index) => (
                <a key={index} className="secondary" href={apiClient.automationScreenshotUrl(detail.id, latest.id, index)} target="_blank" rel="noopener noreferrer">Screenshot {index + 1}</a>
              ))}</p>
            ) : null}
            {detail.resume_download_url ? <p><a className="secondary" href={detail.resume_download_url}>Download resume PDF</a></p> : null}
            {detail.answer_sheet.length && ["NEEDS_HUMAN", "AWAITING_APPROVAL", "FAILED"].includes(job.status) ? (
              <section className="automation-sheet">
                <h3>Answer sheet to copy</h3>
                <dl>
                  {detail.answer_sheet.map((item) => (
                    <div key={item.question}><dt>{item.question}</dt><dd>{item.answer ?? <span className="muted">{item.note ?? "Needs your answer."}</span>}</dd></div>
                  ))}
                </dl>
              </section>
            ) : null}
            <section className="automation-questions">
              <h3>Questions on this application</h3>
              {detail.questions.length ? (
                <ul>
                  {detail.questions.map((question) => (
                    <QuestionRow key={question.id} question={question} locked={locked} pending={pending} onSave={(value, save) => onAnswer(question.id, value, save)} />
                  ))}
                </ul>
              ) : <p className="muted">Questions appear after your worker opens the form for the first time.</p>}
            </section>
            <section className="application-history">
              <h3>Activity</h3>
              <ol>
                {detail.events.map((event) => (
                  <li key={event.id}>
                    <strong>{event.to_status ? (STATUS_LABELS[event.to_status] ?? event.to_status) : event.event_type.replaceAll("_", " ").toLowerCase()}</strong>
                    <span>{dateTime(event.created_at)} · {event.actor.toLowerCase()}</span>
                    {typeof event.detail?.reason === "string" ? <p>{event.detail.reason}</p> : null}
                  </li>
                ))}
              </ol>
            </section>
          </>
        )}
      </details>
    </article>
  );
}

export function AutomationSettingsCard({ settings, bank, newToken, pending, onCreateToken, onRevokeToken, onDeleteAnswer, onAddAnswer }: {
  settings: AutomationSettings;
  bank: AnswerBankEntry[];
  onAddAnswer?: (question: string, answer: string) => void;
  newToken: string | null;
  pending: boolean;
  onCreateToken: (role: "APPLY" | "REVIEW") => void;
  onRevokeToken: (id: string) => void;
  onDeleteAnswer: (id: string) => void;
}) {
  const workers = settings.workers.filter((worker) => !worker.revoked_at);
  return (
    <section className="auth-card dashboard-card automation-settings">
      <h2>Your computer</h2>
      {workers.some((worker) => worker.last_seen_at) ? (
        <p className="application-saved">Connected · last seen {dateTime(workers.map((worker) => worker.last_seen_at).filter(Boolean).sort().at(-1))}</p>
      ) : <p className="auth-error">Not connected. Set up your computer below so applications can be filled.</p>}
      <ul className="automation-rules">
        <li>{settings.auto_submit_enabled
          ? `Submits by itself only after you approve, at most ${settings.daily_submit_cap} a day (${settings.submissions_today} today).`
          : "Fills forms but never submits for you."}</li>
        <li>Submits only on {settings.site_allowlist.some((site) => site.includes("greenhouse")) ? "Greenhouse, " : ""}Lever and Ashby forms. Everywhere else it fills the form and you click Submit.</li>
        <li>Always stops for CAPTCHAs, sign-ins and verification codes.</li>
      </ul>
      <details className="application-disclosure">
        <summary>Set up or disconnect a computer</summary>
        <p className="muted">Create a key, then paste it into <code>scripts\setup_studentsuccessful.ps1 -Install</code> on that computer.</p>
        {newToken ? <p role="status" className="automation-token">Your key (shown once): <code>{newToken}</code></p> : null}
        <div className="form-actions">
          <button className="secondary" type="button" disabled={pending} onClick={() => onCreateToken("APPLY")}>Create key</button>
          <button className="secondary" type="button" disabled={pending} onClick={() => onCreateToken("REVIEW")}>Create checking-only key</button>
          {workers.map((worker) => (
            <button key={worker.id} className="secondary" type="button" disabled={pending} onClick={() => onRevokeToken(worker.id)}>Disconnect {worker.label}</button>
          ))}
        </div>
      </details>
      <details className="application-disclosure">
        <summary>Saved answers ({bank.length})</summary>
        {bank.length ? (
          <ul className="automation-bank">
            {bank.map((entry) => (
              <li key={entry.id}>
                <p><strong>{entry.question}</strong></p>
                <p>{entry.answer_value} <span className="muted">· {RISK_LABELS[entry.risk_level]}</span></p>
                <button className="secondary" type="button" disabled={pending} onClick={() => onDeleteAnswer(entry.id)}>Delete saved answer</button>
              </li>
            ))}
          </ul>
        ) : null}
        {onAddAnswer ? <AddAnswerForm pending={pending} onAdd={onAddAnswer} /> : null}
      </details>
    </section>
  );
}

const COMMON_QUESTIONS = [
  "When are you available to start?",
  "Are you willing to relocate?",
  "What are your salary expectations?",
];

/** Save an answer before any form asks: it is reused when the same question appears. */
function AddAnswerForm({ pending, onAdd }: { pending: boolean; onAdd: (question: string, answer: string) => void }) {
  const [question, setQuestion] = useState(COMMON_QUESTIONS[0]);
  const [answer, setAnswer] = useState("");
  return (
    <form
      className="automation-bank-add"
      onSubmit={(event) => {
        event.preventDefault();
        if (question.trim() && answer.trim()) { onAdd(question.trim(), answer.trim()); setAnswer(""); }
      }}
    >
      <label htmlFor="bank-question">Question</label>
      <input id="bank-question" list="bank-common-questions" value={question} onChange={(e) => setQuestion(e.target.value)} />
      <datalist id="bank-common-questions">
        {COMMON_QUESTIONS.map((q) => <option key={q} value={q} />)}
      </datalist>
      <label htmlFor="bank-answer">Your answer</label>
      <input id="bank-answer" value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="e.g. Any time" />
      <button className="secondary" type="submit" disabled={pending || !question.trim() || !answer.trim()}>Save answer</button>
    </form>
  );
}

export function AutomationPage() {
  const { user, error: sessionError, refresh } = useAuth();
  const handleUnauthorized = useCallback(() => { void refresh().catch(() => {}); }, [refresh]);
  const [items, setItems] = useState<AutomationJobSummary[] | null>(null);
  const [details, setDetails] = useState<Record<string, AutomationJob>>({});
  const [settings, setSettings] = useState<AutomationSettings | null>(null);
  const [bank, setBank] = useState<AnswerBankEntry[]>([]);
  const [newToken, setNewToken] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [pendingIds, setPendingIds] = useState<Set<string>>(() => new Set());

  const groups = groupQueue(items ?? []);

  function handleError(reason: unknown) {
    setSuccess("");
    setError(authErrorMessage(reason));
    if (reason instanceof ApiError && reason.status === 401) void refresh().catch(() => {});
  }

  useEffect(() => {
    if (!user) return;
    let active = true;
    setError("");
    Promise.all([apiClient.listAutomationQueue(), apiClient.getAutomationSettings(), apiClient.listAnswerBank()])
      .then(([queue, nextSettings, nextBank]) => {
        if (!active) return;
        setItems(queue);
        setSettings(nextSettings);
        setBank(nextBank);
      })
      .catch((reason) => { if (active) handleError(reason); });
    return () => { active = false; };
  }, [attempt, user]);

  async function mutate(id: string, message: string, run: () => Promise<AutomationJob>) {
    setPendingIds((current) => new Set(current).add(id));
    setError("");
    setSuccess("");
    try {
      const updated = await run();
      setDetails((current) => ({ ...current, [updated.id]: updated }));
      setItems((current) => current?.map((item) => item.id === updated.id ? updated : item) ?? current);
      setSuccess(message);
    } catch (reason) {
      handleError(reason);
    } finally {
      setPendingIds((current) => { const next = new Set(current); next.delete(id); return next; });
    }
  }

  async function settingsChange(run: () => Promise<void>) {
    setPendingIds((current) => new Set(current).add("settings"));
    setError("");
    try {
      await run();
      setAttempt((value) => value + 1);
    } catch (reason) {
      handleError(reason);
    } finally {
      setPendingIds((current) => { const next = new Set(current); next.delete("settings"); return next; });
    }
  }

  return (
    <main className="auth-shell dashboard-shell applications-shell">
      <Link href="/" className="brand">StudentSuccessful</Link>
      <PageHeader title="Automation" description="Queue applications, answer their questions, and let your local worker fill supported employer forms." />
      {sessionError ? <p role="alert" className="auth-error">{sessionError}</p>
        : user === undefined ? <LoadingState label="Checking your session…" />
          : user === null ? <p>Please <Link href="/login">Login</Link> to view automation.</p>
            : isDemoModeEnabled() ? <DemoAutomationNotice />
            : (
              <>
                {error && items !== null ? <p role="alert" className="auth-error">{error}</p> : null}
                {success && <p role="status" className="application-saved">{success}</p>}
                {items === null ? (
                  error ? (
                    <section className="auth-card dashboard-card">
                      <p role="alert" className="auth-error">Could not load automation. {error}</p>
                      <button className="secondary" type="button" onClick={() => setAttempt((value) => value + 1)}>Retry automation</button>
                    </section>
                  ) : <LoadingState label="Loading automation…" />
                ) : (
                  <>
                    {!items.length ? (
                      <section className="auth-card dashboard-card automation-empty">
                        <h2>Nothing queued yet</h2>
                        <p className="muted">New roles are prepared every afternoon. Prepared applications appear here for your approval.</p>
                        <Link className="secondary" href="/jobs">Browse jobs</Link>
                      </section>
                    ) : (
                      <>
                        <nav className="automation-summary" aria-label="Applications by next step">
                          {groups.map((group) => (
                            <a key={group.key} href={`#queue-${group.key}`} data-group={group.key}>
                              <strong>{group.items.length}</strong>
                              <span>{group.title}</span>
                            </a>
                          ))}
                        </nav>
                        {groups.map((group) => (
                          <section key={group.key} id={`queue-${group.key}`} className="automation-group" data-group={group.key}
                            aria-labelledby={`queue-${group.key}-title`}>
                            <header>
                              <h2 id={`queue-${group.key}-title`}>{group.title} <span className="automation-count">{group.items.length}</span></h2>
                              <p className="muted">{group.hint}</p>
                            </header>
                            <div className="applications-list">
                              {group.items.map((summary) => (
                              <AutomationJobCard
                                key={summary.id}
                                summary={summary}
                                detail={details[summary.id] ?? null}
                                pending={pendingIds.has(summary.id)}
                                onOpen={() => void apiClient.getAutomationJob(summary.id).then((detail) => setDetails((current) => ({ ...current, [detail.id]: detail }))).catch(handleError)}
                                onRefreshResume={() => void mutate(summary.id, "Using your newest resume. The form will be filled again for you to check.", () => apiClient.selectLatestAutomationResume(summary.id, (details[summary.id] ?? summary).tailored_revision_id))}
                                onManualConfirm={(revisionId, note) => void mutate(summary.id, "Manual submission recorded.", () => apiClient.confirmManualSubmission(summary.id, revisionId, note))}
                                onAction={(action) => void mutate(summary.id, action === "approve" ? "Approved these exact answers." : "Queue updated.", () => apiClient.controlAutomation(summary.id, action))}
                                onMode={(mode) => void mutate(summary.id, "Mode updated.", () => apiClient.setAutomationMode(summary.id, mode))}
                                onFinish={() => void mutate(summary.id, "Your worker will open the form in a window on your computer.", async () => {
                                  if (summary.mode !== "ASSISTED") await apiClient.setAutomationMode(summary.id, "ASSISTED");
                                  return apiClient.controlAutomation(summary.id, "start");
                                })}
                                onAnswer={(questionId, value, save) => void mutate(summary.id, "Answer saved. Run again to fill it.", () => apiClient.answerAutomationQuestion(summary.id, questionId, value, save))}
                              />
                              ))}
                            </div>
                          </section>
                        ))}
                      </>
                    )}
                    <MailInbox onUnauthorized={handleUnauthorized} />
                    <details className="automation-settings-disclosure">
                      <summary>Settings <span className="muted">your computer and saved answers</span></summary>
                      {settings ? (
                      <AutomationSettingsCard
                        settings={settings}
                        bank={bank}
                        newToken={newToken}
                        pending={pendingIds.has("settings")}
                        onCreateToken={(role) => void settingsChange(async () => { setNewToken((await apiClient.createAutomationWorkerToken(role === "REVIEW" ? "My computer · reviewer" : "My computer", [role])).token); })}
                        onRevokeToken={(id) => void settingsChange(async () => { await apiClient.revokeAutomationWorkerToken(id); setNewToken(null); })}
                        onDeleteAnswer={(id) => void settingsChange(() => apiClient.deleteAnswerBankEntry(id))}
                        onAddAnswer={(question, answer) => void settingsChange(async () => { await apiClient.createAnswerBankEntry(question, answer); })}
                      />
                    ) : null}
                    </details>
                  </>
                )}
              </>
            )}
    </main>
  );
}

/** The demo cannot fill real forms, so it explains the daily flow instead of failing. */
function DemoAutomationNotice() {
  const steps = [
    ["Roles are checked", "Every morning, new internships, co-ops and new-grad roles are verified on the employer's own page."],
    ["Applications are prepared", "Your resume and cover letter are tailored from your saved experience, and the official form is filled."],
    ["You approve", "You read the filled form, confirm you can work that term, and send it with one click."],
  ];
  return (
    <section className="auth-card dashboard-card demo-automation" aria-labelledby="demo-automation-title">
      <h2 id="demo-automation-title">How automation works in your account</h2>
      <p className="muted">The demo never fills or sends real applications. In your own workspace, each day runs like this:</p>
      <ol className="demo-automation-steps">
        {steps.map(([title, body], index) => (
          <li key={title}>
            <span aria-hidden="true">{index + 1}</span>
            <div><strong>{title}</strong><p>{body}</p></div>
          </li>
        ))}
      </ol>
    </section>
  );
}
