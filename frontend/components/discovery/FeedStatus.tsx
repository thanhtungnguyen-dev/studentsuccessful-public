"use client";

import { useEffect, useState } from "react";

import { apiClient, type DiscoveryStatus } from "../../lib/api/client";

function when(value: string | null | undefined): string {
  if (!value) return "never";
  return new Intl.DateTimeFormat("en", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(new Date(value));
}

/** Why the verified feed is empty, from stored data only. Never blames the user's profile. */
export function feedMessage(status: DiscoveryStatus): string {
  if (status.diagnosis === "NO_JOBS_SYNCED") {
    return "No jobs have been synced yet. Discovery runs outside StudentSuccessful and adds postings only after checking them on the employer's official page.";
  }
  if (status.diagnosis === "NO_FRESH_VERIFICATION") {
    return `${status.stored_jobs} stored ${status.stored_jobs === 1 ? "posting is" : "postings are"} waiting for a fresh check on the official employer page `
      + `(last check: ${when(status.last_official_verification_at)}; proof is kept for ${status.verification_window_hours} hours). `
      + `Next scheduled check: ${when(status.next_schedule_target_at)}, if the local runner is on.`;
  }
  return `${status.published_jobs} verified ${status.published_jobs === 1 ? "posting" : "postings"}. Last official check: ${when(status.last_official_verification_at)}.`;
}

export function FeedStatus() {
  const [status, setStatus] = useState<DiscoveryStatus | null>(null);
  useEffect(() => {
    let active = true;
    apiClient.getDiscoveryStatus().then((next) => { if (active) setStatus(next); }).catch(() => {});
    return () => { active = false; };
  }, []);
  if (!status || status.diagnosis === "OK") return null;
  return <p className="muted" role="status">{feedMessage(status)}</p>;
}
