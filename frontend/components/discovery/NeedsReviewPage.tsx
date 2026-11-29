"use client";
import { LoadingState } from "../ui/LoadingState";

import Link from "next/link";
import { PageHeader } from "../ui/PageHeader";
import { useEffect, useState } from "react";

import {
  ApiError,
  apiClient,
  authErrorMessage,
  type DiscoveryReviewItem,
  type DiscoveryReviewList,
} from "../../lib/api/client";
import { useAuth } from "../auth/AuthProvider";
import { safeApplicationUrl } from "../../lib/jobs/applicationUrl";

function when(value: string | null | undefined): string {
  if (!value) return "Not recorded";
  return new Intl.DateTimeFormat("en", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(new Date(value));
}

function safeHost(url: string): string {
  try { return new URL(url).hostname; } catch { return ""; }
}

export function ReviewItem({ item, pending = false, onDecide }: {
  item: DiscoveryReviewItem;
  pending?: boolean;
  onDecide?: (decision: "APPROVE" | "DISMISS") => void;
}) {
  const official = safeApplicationUrl(item.official_url);
  const jobBoard = /(^|\.)(linkedin|indeed|glassdoor|ziprecruiter)\.[a-z.]+$/i.test(safeHost(item.official_url));
  return (
    <article className="alert-card">
      <p className="alert-unread">{item.failure_reason.replaceAll("_", " ")}</p>
      <strong>{item.role}</strong>
      <p className="muted">{[item.employer, ...item.locations].filter(Boolean).join(" · ")}</p>
      {item.missing_evidence.length ? (
        <p className="muted">Missing evidence: {item.missing_evidence.map((flag) => flag.replaceAll("_", " ").toLowerCase()).join(", ")}</p>
      ) : null}
      {item.evidence_summary ? <p className="muted">{item.evidence_summary}</p> : null}
      <p className="muted">Last attempt {when(item.last_attempt_at)} · First seen {when(item.first_seen_at)}</p>
      <div className="job-actions">
        {official ? (
          <a className="secondary" href={official} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">
            Open posting
          </a>
        ) : <p className="muted">The link could not be opened safely.</p>}
        {onDecide && !jobBoard ? (
          <button className="primary" type="button" disabled={pending} onClick={() => onDecide("APPROVE")}>
            Looks good, continue
          </button>
        ) : null}
        {onDecide ? (
          <button className="secondary" type="button" disabled={pending} onClick={() => onDecide("DISMISS")}>
            Not for me
          </button>
        ) : null}
      </div>
      {onDecide && jobBoard ? (
        <p className="muted">This is a job-board link. Find the posting on the employer's own site to apply; it cannot continue automatically.</p>
      ) : null}
    </article>
  );
}

export function NeedsReviewPage() {
  const { user, error: sessionError, refresh } = useAuth();
  const [queue, setQueue] = useState<DiscoveryReviewList | null>(null);
  const [error, setError] = useState("");
  const [unavailable, setUnavailable] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [deciding, setDeciding] = useState<string | null>(null);
  const [notice, setNotice] = useState("");

  async function decide(key: string, decision: "APPROVE" | "DISMISS") {
    setDeciding(key);
    setError("");
    try {
      await apiClient.decideDiscoveryReview(key, decision);
      setQueue((current) => current ? { ...current, total: Math.max(0, current.total - 1),
        items: current.items.filter((entry) => entry.pipeline_job_key !== key) } : current);
      setNotice(decision === "APPROVE"
        ? "Approved. The next daily run adds it to Jobs, prepares your resume and answers, and queues it."
        : "Dismissed.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save your decision.");
    } finally {
      setDeciding(null);
    }
  }

  function handleError(reason: unknown) {
    if (reason instanceof ApiError && reason.status === 404) {
      setUnavailable(true);
      return;
    }
    setError(authErrorMessage(reason));
    if (reason instanceof ApiError && reason.status === 401) void refresh().catch(() => {});
  }

  async function loadMore() {
    if (!queue) return;
    setLoadingMore(true);
    setError("");
    try {
      const next = await apiClient.listDiscoveryReview(queue.items.length);
      setQueue((current) => current === null ? next : { ...next, items: [...current.items, ...next.items] });
    } catch (reason) {
      handleError(reason);
    } finally {
      setLoadingMore(false);
    }
  }

  useEffect(() => {
    if (!user) return;
    let active = true;
    setQueue(null);
    setError("");
    setUnavailable(false);
    apiClient.listDiscoveryReview()
      .then((next) => {
        if (active) setQueue(next);
      })
      .catch((reason) => {
        if (active) handleError(reason);
      });
    return () => {
      active = false;
    };
  }, [attempt, user]);

  return (
    <main className="auth-shell dashboard-shell alerts-shell">
      <Link href="/" className="brand">StudentSuccessful</Link>
      <PageHeader
        title="Needs review"
        description="Postings the system could not confirm by itself. Check the posting: if it is real and open, let it continue; otherwise dismiss it."
      />
      {sessionError ? <p role="alert" className="auth-error">{sessionError}</p>
        : user === undefined ? <LoadingState label="Checking your session…" />
          : user === null ? <p>Please <Link href="/login">Login</Link> to view this page.</p>
            : unavailable ? (
              <section className="auth-card dashboard-card">
                <p className="muted">This private queue is only available to the discovery operator account.</p>
                <Link className="secondary" href="/jobs">Browse verified jobs</Link>
              </section>
            ) : error && queue === null ? (
              <section className="auth-card dashboard-card">
                <p role="alert" className="auth-error">Could not load the review queue. {error}</p>
                <button className="secondary" type="button" onClick={() => setAttempt((value) => value + 1)}>Retry review queue</button>
              </section>
            ) : queue === null ? <LoadingState label="Loading the review queue…" />
              : (
                <section className="auth-card dashboard-card">
                  <header>
                    <h2>Postings to check by hand</h2>
                    <p className="muted">{queue.total} open{queue.last_synced_at ? ` · updated ${when(queue.last_synced_at)}` : ""}</p>
                  </header>
                  {error ? <p role="alert" className="auth-error">{error}</p> : null}
                  {notice ? <p role="status" className="application-saved">{notice}</p> : null}
                  {queue.items.length === 0 ? (
                    <p className="muted">Nothing is waiting for review. Every open posting discovery found was verified, closed or rejected.</p>
                  ) : (
                    <ul className="alerts-list">
                      {queue.items.map((item) => <li key={item.pipeline_job_key}><ReviewItem item={item} pending={deciding === item.pipeline_job_key} onDecide={(decision) => void decide(item.pipeline_job_key, decision)} /></li>)}
                    </ul>
                  )}
                  {queue.items.length < queue.total ? (
                    <button className="secondary" type="button" disabled={loadingMore} onClick={() => void loadMore()}>
                      {loadingMore ? "Loading…" : "Show more"}
                    </button>
                  ) : null}
                </section>
              )}
    </main>
  );
}
