import { createElement as h } from "react";
import { renderToStaticMarkup as render } from "react-dom/server";
import { expect, it } from "vitest";

import { BreakdownTable, ConversionTable, DrillDown, KpiRow, SegmentList, percent, rangeStart } from "../../components/analytics/AnalyticsPage";
import { WorkspaceNavigation } from "../../components/shell/AppShell";
import type { AnalyticsApplications, AnalyticsFunnel, AnalyticsOverview } from "../api/client";

const overview: AnalyticsOverview = {
  kpis: {
    applied: 7, awaiting_response: 1, no_response: 1, assessments: 1, recruiter_screens: 0, r1_invited: 3, r1_completed: 1,
    r2_invited: 2, r2_completed: 0, interview_round_unknown: 0, offers: 2, direct_offers: 1, rejections: 3, withdrawn: 0, needs_review: 0,
  },
  conversions: [
    { label: "First round → second round", numerator: 2, denominator: 3, rate: 0.6667, small_sample: true },
    { label: "Second round → offer", numerator: 0, denominator: 0, rate: null, small_sample: true },
  ],
  rejection_stages: [{ key: "AFTER_R2", label: "After second round", count: 1, application_ids: ["a"] }],
  small_sample_threshold: 20, no_response_days: 30, generated_at: "2026-11-14T12:00:00Z",
};
const funnel: AnalyticsFunnel = [
  { stage: "APPLIED", label: "Applied", count: 7, share_of_applied: 1, application_ids: ["a", "b"] },
  { stage: "R1", label: "First round", count: 3, share_of_applied: 0.4286, application_ids: ["a"] },
  { stage: "OFFER", label: "Offer", count: 2, share_of_applied: 0.2857, application_ids: ["b"] },
];
const applications: AnalyticsApplications = [
  { id: "a", job_title: "Backend Intern", company_name: "Alpha & Co", applied_at: "2026-11-02T12:00:00Z", status: "REJECTED", outcome: "REJECTED", highest_stage: "R2", rejection_category: "AFTER_R2" },
  { id: "b", job_title: "Data Intern", company_name: "Bravo", applied_at: "2026-11-03T12:00:00Z", status: "APPLIED", outcome: "NO_RESPONSE", highest_stage: "APPLIED", rejection_category: null },
];
const noop = () => {};

it("shows invited and completed separately and flags direct offers", () => {
  const html = render(h(KpiRow, { overview, funnel, onSelect: noop }));
  expect(html).toContain("1 completed");
  expect(html).toContain("1 without a recorded round");
  expect(html).toContain("1 quiet for 30+ days");
  expect(html).toMatch(/<button type="button" class="analytics-kpi"><span class="analytics-kpi-value">7<\/span><span>Applied<\/span>/);
});

it("states the real denominator and never divides by zero", () => {
  const html = render(h(ConversionTable, { overview }));
  expect(html).toContain("<td>67%</td><td>2 of 3");
  expect(html).toContain("<td>—</td><td>0 of 0</td>");
  expect(html).toContain("fewer than 20 applications");
  expect(percent(null)).toBe("—");
});

it("lists the real applications behind a segment and links to the tracker", () => {
  const html = render(h(DrillDown, { selection: { label: "Second rounds", ids: ["a"] }, applications, onClear: noop }));
  expect(html).toContain("Second rounds: 1 application");
  expect(html).toContain('href="/applications?q=Alpha%20%26%20Co"');
  expect(html).toContain("reached Second round · Rejected");
  expect(html).not.toContain("Bravo");
  expect(render(h(DrillDown, { selection: null, applications, onClear: noop }))).toBe("");
});

it("gives every chart segment a keyboard button and a labelled breakdown", () => {
  const segments = render(h(SegmentList, { onSelect: noop, segments: [{ key: "R1", label: "First round", count: 3, detail: "43% of applied", ids: ["a"] }, { key: "R2", label: "Second round", count: 0, ids: [] }] }));
  expect(segments).toContain("<strong>3</strong>");
  expect(segments).toMatch(/disabled=""><span>Second round<\/span>/);
  const table = render(h(BreakdownTable, { onSelect: noop, breakdown: { dimension: "portal", label: "How you applied", note: "Descriptive only.", groups: [{ key: "Recorded by you", applied: 7, reached_r1: 3, reached_r2: 2, offers: 2, rejected: 3, small_sample: true, application_ids: ["a"] }] } }));
  expect(table).toContain('<th scope="col">How you applied</th>');
  expect(table).toContain("small sample");
  expect(table).toContain("Descriptive only.");
});

it("computes the window start in the configured timezone and adds Analytics to navigation", () => {
  expect(rangeStart("30", new Date("2026-11-14T03:00:00Z"))).toBe("2026-10-14");
  expect(rangeStart("30", new Date("2026-11-14T03:00:00Z"), "UTC")).toBe("2026-10-15");
  expect(rangeStart("all")).toBeNull();
  expect(render(h(WorkspaceNavigation, { pathname: "/analytics" }))).toContain('href="/analytics"');
});
