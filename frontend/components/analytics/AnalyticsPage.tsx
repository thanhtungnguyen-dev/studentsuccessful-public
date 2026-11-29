"use client";
import { LoadingState } from "../ui/LoadingState";

import Link from "next/link";
import { PageHeader } from "../ui/PageHeader";
import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import {
  ApiError,
  apiClient,
  authErrorMessage,
  type AnalyticsApplications,
  type AnalyticsBreakdown,
  type AnalyticsDimension,
  type AnalyticsFunnel,
  type AnalyticsOverview,
} from "../../lib/api/client";
import { useAuth } from "../auth/AuthProvider";

type Data = Awaited<ReturnType<typeof apiClient.getAnalytics>>;
export type Selection = { label: string; ids: string[] } | null;

const RANGES = [{ value: "30", label: "Last 30 days" }, { value: "90", label: "Last 90 days" }, { value: "365", label: "Last 12 months" }, { value: "all", label: "All time" }];
const DIMENSIONS: Array<{ value: AnalyticsDimension; label: string }> = [
  { value: "source", label: "First recorded source" }, { value: "role", label: "Role" }, { value: "portal", label: "How you applied" }, { value: "resume", label: "Resume used" },
];
const OUTCOMES: Record<string, string> = { ACTIVE: "Waiting", REJECTED: "Rejected", OFFERED: "Offer", WITHDRAWN: "Withdrawn", NO_RESPONSE: "No response yet" };
const STAGES: Record<string, string> = { APPLIED: "Applied", OA: "Assessment", RECRUITER_SCREEN: "Recruiter screen", INTERVIEW_UNKNOWN: "Interview · round not recorded", R1: "First round", R2: "Second round", R3_PLUS: "Later rounds", OFFER: "Offer" };
const COLORS = { brand: "var(--brand)", success: "var(--success)", warning: "var(--warning)", muted: "var(--text-muted)" };

export function percent(rate: number | null): string {
  return rate === null ? "—" : `${Math.round(rate * 100)}%`;
}

export function rangeStart(range: string, today = new Date(), timezone = "America/Edmonton"): string | null {
  if (range === "all") return null;
  const parts = new Intl.DateTimeFormat("en", { timeZone: timezone, year: "numeric", month: "numeric", day: "numeric" }).formatToParts(today);
  const number = (type: string) => Number(parts.find((part) => part.type === type)!.value);
  const start = new Date(Date.UTC(number("year"), number("month") - 1, number("day") - Number(range)));
  return start.toISOString().slice(0, 10);
}

function shortDate(value: string): string {
  return new Intl.DateTimeFormat("en", { month: "short", day: "numeric", timeZone: "UTC" }).format(new Date(value));
}

function readParam(name: string, allowed: string[], fallback: string): string {
  if (typeof window === "undefined") return fallback;
  const value = new URLSearchParams(window.location.search).get(name);
  return value && allowed.includes(value) ? value : fallback;
}

export function KpiRow({ overview, onSelect, funnel }: { overview: AnalyticsOverview; funnel: AnalyticsFunnel; onSelect: (selection: Selection) => void }) {
  const k = overview.kpis;
  const step = (stage: string) => funnel.find((item) => item.stage === stage);
  const tiles: Array<{ label: string; value: number; hint?: string; ids?: string[] }> = [
    { label: "Applied", value: k.applied, ids: step("APPLIED")?.application_ids },
    { label: "Waiting for a reply", value: k.awaiting_response, hint: k.no_response ? `${k.no_response} quiet for ${overview.no_response_days}+ days` : undefined },
    { label: "Assessments", value: k.assessments, ids: step("OA")?.application_ids },
    { label: "First rounds", value: k.r1_invited, hint: `${k.r1_completed} completed`, ids: step("R1")?.application_ids },
    { label: "Second rounds", value: k.r2_invited, hint: `${k.r2_completed} completed`, ids: step("R2")?.application_ids },
    { label: "Offers", value: k.offers, hint: k.direct_offers ? `${k.direct_offers} without a recorded round` : undefined, ids: step("OFFER")?.application_ids },
    { label: "Rejections", value: k.rejections },
  ];
  return (
    <ul className="analytics-kpis">
      {tiles.map((tile) => (
        <li key={tile.label}>
          {tile.ids?.length ? (
            <button type="button" className="analytics-kpi" onClick={() => onSelect({ label: tile.label, ids: tile.ids ?? [] })}>
              <span className="analytics-kpi-value">{tile.value}</span><span>{tile.label}</span>{tile.hint ? <span className="muted">{tile.hint}</span> : null}
            </button>
          ) : (
            <div className="analytics-kpi">
              <span className="analytics-kpi-value">{tile.value}</span><span>{tile.label}</span>{tile.hint ? <span className="muted">{tile.hint}</span> : null}
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Keyboard and screen-reader path to every chart segment; also the values at a glance. */
export function SegmentList({ segments, onSelect }: { segments: Array<{ key: string; label: string; count: number; detail?: string; ids: string[] }>; onSelect: (selection: Selection) => void }) {
  return (
    <ul className="analytics-segments">
      {segments.map((segment) => (
        <li key={segment.key}>
          <button type="button" className="secondary" disabled={!segment.count} onClick={() => onSelect({ label: segment.label, ids: segment.ids })}>
            <span>{segment.label}</span> <strong>{segment.count}</strong>{segment.detail ? <span className="muted"> · {segment.detail}</span> : null}
          </button>
        </li>
      ))}
    </ul>
  );
}

export function ConversionTable({ overview }: { overview: AnalyticsOverview }) {
  return (
    <div className="analytics-table-scroll">
      <table className="analytics-table">
        <caption className="sr-only">Conversion between stages</caption>
        <thead><tr><th scope="col">Step</th><th scope="col">Rate</th><th scope="col">Count</th></tr></thead>
        <tbody>
          {overview.conversions.map((row) => (
            <tr key={row.label}>
              <th scope="row">{row.label}</th>
              <td>{percent(row.rate)}</td>
              <td>{row.numerator} of {row.denominator}{row.small_sample && row.denominator > 0 ? <span className="muted"> · small sample</span> : null}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted">With fewer than {overview.small_sample_threshold} applications in a step, treat the rate as a rough indication only.</p>
    </div>
  );
}

export function BreakdownTable({ breakdown, onSelect }: { breakdown: AnalyticsBreakdown; onSelect: (selection: Selection) => void }) {
  return (
    <div className="analytics-table-scroll">
      <table className="analytics-table">
        <caption className="sr-only">Applications by {breakdown.label}</caption>
        <thead><tr><th scope="col">{breakdown.label}</th><th scope="col">Applied</th><th scope="col">First round</th><th scope="col">Second round</th><th scope="col">Offers</th><th scope="col">Rejected</th></tr></thead>
        <tbody>
          {breakdown.groups.map((group) => (
            <tr key={group.key}>
              <th scope="row"><button type="button" className="analytics-link" onClick={() => onSelect({ label: `${breakdown.label}: ${group.label ?? group.key}`, ids: group.application_ids })}>{group.label ?? group.key}</button>{group.small_sample ? <span className="muted"> · small sample</span> : null}</th>
              <td>{group.applied}</td><td>{group.reached_r1}</td><td>{group.reached_r2}</td><td>{group.offers}</td><td>{group.rejected}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted">{breakdown.note}</p>
    </div>
  );
}

export function DrillDown({ selection, applications, onClear }: { selection: Selection; applications: AnalyticsApplications; onClear: () => void }) {
  if (!selection) return null;
  const wanted = new Set(selection.ids);
  const rows = applications.filter((application) => wanted.has(application.id));
  return (
    <section className="auth-card dashboard-card analytics-drill" aria-live="polite">
      <header className="analytics-card-header">
        <h2>{selection.label}: {rows.length} application{rows.length === 1 ? "" : "s"}</h2>
        <button type="button" className="secondary" onClick={onClear}>Clear selection</button>
      </header>
      <ul>
        {rows.map((application) => (
          <li key={application.id}>
            <Link href={`/applications?q=${encodeURIComponent(application.company_name)}`}>{application.job_title} · {application.company_name}</Link>
            <span className="muted"> · applied {shortDate(application.applied_at)} · reached {STAGES[application.highest_stage] ?? application.highest_stage} · {OUTCOMES[application.outcome]}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ChartFrame({ label, children }: { label: string; children: React.ReactElement }) {
  return <div className="analytics-chart" role="img" aria-label={label}><ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer></div>;
}

export function AnalyticsContent({ data, dimension, onDimension, selection, onSelect }: {
  data: Data; dimension: AnalyticsDimension; onDimension: (value: AnalyticsDimension) => void; selection: Selection; onSelect: (selection: Selection) => void;
}) {
  const { overview, funnel, weeks, breakdown, applications } = data;
  if (!overview.kpis.applied) {
    return (
      <section className="auth-card dashboard-card">
        <h2>No applications in this period</h2>
        <p className="muted">Choose a longer period, or add the roles you have applied to in Applications.</p>
        <Link className="secondary" href="/applications">Open Applications</Link>
      </section>
    );
  }
  const weekRows = weeks.map((week) => ({ ...week, name: shortDate(week.week_start) }));
  const byId = (ids: string[], label: string) => onSelect({ label, ids });
  return (
    <>
      <KpiRow overview={overview} funnel={funnel} onSelect={onSelect} />
      {overview.kpis.needs_review ? <p className="analytics-note"><Link href="/automation">{overview.kpis.needs_review} email update{overview.kpis.needs_review === 1 ? "" : "s"} waiting for your review</Link> — these are not counted until you accept them.</p> : null}
      {overview.kpis.interview_round_unknown ? <p className="analytics-note muted">{overview.kpis.interview_round_unknown} application{overview.kpis.interview_round_unknown === 1 ? " was" : "s were"} marked Interview without a recorded round, so {overview.kpis.interview_round_unknown === 1 ? "it is" : "they are"} not counted as a first round.</p> : null}
      <DrillDown selection={selection} applications={applications} onClear={() => onSelect(null)} />
      <div className="analytics-grid">
        <section className="auth-card dashboard-card">
          <h2>How far applications got</h2>
          
          <ChartFrame label="Bar chart of applications that reached each stage">
            <BarChart data={funnel} layout="vertical" margin={{ left: 24, right: 16 }}>
              <CartesianGrid horizontal={false} stroke="var(--border-subtle)" />
              <XAxis type="number" allowDecimals={false} />
              <YAxis type="category" dataKey="label" width={96} />
              <Tooltip cursor={{ fill: "var(--surface-hover)" }} />
              <Bar dataKey="count" name="Applications" fill={COLORS.brand} radius={[0, 4, 4, 0]} animationDuration={300} onClick={(entry) => { const row = entry as unknown as AnalyticsFunnel[number]; byId(row.application_ids, row.label); }} cursor="pointer" />
            </BarChart>
          </ChartFrame>
          <SegmentList onSelect={onSelect} segments={funnel.map((step) => ({ key: step.stage, label: step.label, count: step.count, detail: `${percent(step.share_of_applied)} of applied`, ids: step.application_ids }))} />
          <ConversionTable overview={overview} />
        </section>
        <section className="auth-card dashboard-card">
          <h2>Where rejections happened</h2>
          
          {overview.kpis.rejections ? (
            <ChartFrame label="Bar chart of rejections by the stage reached">
              <BarChart data={overview.rejection_stages.filter((stage) => stage.count)} margin={{ left: 0, right: 16 }}>
                <CartesianGrid vertical={false} stroke="var(--border-subtle)" />
                <XAxis dataKey="label" interval={0} tick={{ fontSize: 12 }} />
                <YAxis allowDecimals={false} width={32} />
                <Tooltip cursor={{ fill: "var(--surface-hover)" }} />
                <Bar dataKey="count" name="Rejections" fill={COLORS.muted} radius={[4, 4, 0, 0]} animationDuration={300} onClick={(entry) => { const row = entry as unknown as AnalyticsOverview["rejection_stages"][number]; byId(row.application_ids, `Rejected: ${row.label}`); }} cursor="pointer" />
              </BarChart>
            </ChartFrame>
          ) : <p>No rejections recorded in this period.</p>}
          <SegmentList onSelect={onSelect} segments={overview.rejection_stages.filter((stage) => stage.count).map((stage) => ({ key: stage.key, label: `Rejected: ${stage.label}`, count: stage.count, ids: stage.application_ids }))} />
        </section>
        <section className="auth-card dashboard-card analytics-wide">
          <h2>By the week you applied</h2>
          
          <ChartFrame label="Weekly bar chart of applications sent, first rounds, offers and rejections">
            <BarChart data={weekRows} margin={{ left: 0, right: 16 }}>
              <CartesianGrid vertical={false} stroke="var(--border-subtle)" />
              <XAxis dataKey="name" tick={{ fontSize: 12 }} />
              <YAxis allowDecimals={false} width={32} />
              <Tooltip cursor={{ fill: "var(--surface-hover)" }} />
              <Legend />
              <Bar dataKey="applied" name="Applied" fill={COLORS.brand} animationDuration={300} onClick={(entry) => { const row = entry as unknown as (typeof weekRows)[number]; byId(row.application_ids, `Week of ${row.name}`); }} cursor="pointer" />
              <Bar dataKey="reached_r1" name="Reached first round" fill={COLORS.warning} animationDuration={300} />
              <Bar dataKey="offers" name="Offers" fill={COLORS.success} animationDuration={300} />
              <Bar dataKey="rejected" name="Rejected" fill={COLORS.muted} animationDuration={300} />
            </BarChart>
          </ChartFrame>
          <SegmentList onSelect={onSelect} segments={weekRows.filter((week) => week.applied).map((week) => ({ key: week.week_start, label: `Week of ${week.name}`, count: week.applied, ids: week.application_ids }))} />
        </section>
        <section className="auth-card dashboard-card analytics-wide">
          <header className="analytics-card-header">
            <h2>Compare groups</h2>
            <label>Group by <select value={dimension} onChange={(event) => onDimension(event.currentTarget.value as AnalyticsDimension)}>{DIMENSIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
          </header>
          <BreakdownTable breakdown={breakdown} onSelect={onSelect} />
        </section>
      </div>
      <p className="muted analytics-updated">Updated {new Intl.DateTimeFormat("en", { hour: "numeric", minute: "2-digit" }).format(new Date(overview.generated_at))}. Counts include only applications in your tracker.</p>
    </>
  );
}

export function AnalyticsPage() {
  const { user, error: sessionError, refresh } = useAuth();
  const [range, setRange] = useState(() => readParam("range", RANGES.map((item) => item.value), "90"));
  const [quiet, setQuiet] = useState(() => readParam("quiet", ["30", "45", "60"], "30"));
  const [dimension, setDimension] = useState<AnalyticsDimension>(() => readParam("group", DIMENSIONS.map((item) => item.value), "source") as AnalyticsDimension);
  const [data, setData] = useState<Data | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [selection, setSelection] = useState<Selection>(null);
  const timezone = data?.timezone ?? "America/Edmonton";

  useEffect(() => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    url.searchParams.set("range", range);
    url.searchParams.set("quiet", quiet);
    url.searchParams.set("group", dimension);
    window.history.replaceState(null, "", url.pathname + url.search);
  }, [range, quiet, dimension]);

  useEffect(() => {
    if (!user) return;
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setError("");
    apiClient.getAnalytics(rangeStart(range, new Date(), timezone), Number(quiet), dimension, controller.signal)
      .then((next) => { if (active) { setData(next); setSelection((current) => current && { ...current, ids: current.ids.filter((id) => next.applications.some((a) => a.id === id)) }); } })
      .catch((reason) => {
        if (!active) return;
        setError(authErrorMessage(reason));
        if (reason instanceof ApiError && reason.status === 401) void refresh().catch(() => {});
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; controller.abort(); };
  }, [attempt, dimension, quiet, range, refresh, timezone, user]);

  return (
    <main className="auth-shell dashboard-shell applications-shell">
      <Link href="/" className="brand">StudentSuccessful</Link>
      <PageHeader title="Analytics" description="See how far your applications get and where they stop." />
      {sessionError ? <p role="alert" className="auth-error">{sessionError}</p>
        : user === undefined ? <LoadingState label="Checking your session…" />
          : user === null ? <p>Please <Link href="/login">Login</Link> to view analytics.</p>
            : (
              <>
                <div className="analytics-filters">
                  <label>Applied in <select value={range} onChange={(event) => { setRange(event.currentTarget.value); setSelection(null); }}>{RANGES.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
                  <label>Count as no response after <select value={quiet} onChange={(event) => setQuiet(event.currentTarget.value)}>{["30", "45", "60"].map((days) => <option key={days} value={days}>{days} days</option>)}</select></label>
                  {loading && data ? <span role="status" className="muted">Updating…</span> : null}
                </div>
                {error && data ? <p role="alert" className="auth-error">{error} Showing the last loaded numbers.</p> : null}
                {data === null ? (
                  error ? (
                    <section className="auth-card dashboard-card">
                      <p role="alert" className="auth-error">Could not load analytics. {error}</p>
                      <button className="secondary" type="button" onClick={() => setAttempt((value) => value + 1)}>Retry analytics</button>
                    </section>
                  ) : <LoadingState label="Loading analytics…" />
                ) : (
                  <div aria-busy={loading} style={{ opacity: loading ? 0.68 : 1, transition: "opacity 140ms ease" }}>
                    <AnalyticsContent data={data} dimension={dimension} onDimension={setDimension} selection={selection} onSelect={setSelection} />
                  </div>
                )}
              </>
            )}
    </main>
  );
}
