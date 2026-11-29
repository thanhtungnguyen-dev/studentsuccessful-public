import { createElement as h } from "react";
import { renderToStaticMarkup as render } from "react-dom/server";
import { expect, it } from "vitest";

import { StageTimeline, stageSteps } from "../../components/applications/ApplicationStages";

const ev = (stage: string, extra: Record<string, unknown> = {}) => ({ id: stage, stage, phase: null, rejection_stage: null, occurred_at: "2026-11-20T15:00:00Z", source: "EMAIL", note: null, ...extra });

it("shows the core path and slides progress to the furthest reached stage", () => {
  const { steps, current } = stageSteps({ reached: ["APPLIED", "OA", "R1", "R2"], events: [ev("APPLIED"), ev("OA"), ev("R1"), ev("R2")] });
  expect(steps.map((s) => s.label)).toEqual(["Applied", "Assessment", "Round 1", "Round 2", "Offer"]);
  expect(current).toBe(3);
  const html = render(h(StageTimeline, { history: { reached: ["APPLIED", "R1"], events: [ev("APPLIED"), ev("R1", { note: "First-round interview invitation" })] } }));
  expect(html).toContain("--stage-progress:0.3333");
  expect(html).toContain("First-round interview invitation");
  expect(html).toContain("from a recruiting email");
  expect(html).toContain('aria-pressed="true"');
});

it("uses an unrecorded interview round in place of Round 1 and labels a rejection by stage", () => {
  const history = { reached: ["APPLIED", "INTERVIEW_UNKNOWN"], events: [ev("APPLIED"), ev("INTERVIEW_UNKNOWN"), ev("REJECTION", { rejection_stage: "AFTER_R2" })] };
  const { steps, rejection } = stageSteps(history);
  expect(steps.map((s) => s.stage)).toEqual(["APPLIED", "INTERVIEW_UNKNOWN", "R2", "OFFER"]);
  expect(rejection?.stage).toBe("REJECTION");
  expect(render(h(StageTimeline, { history }))).toContain("Rejected after Round 2");
});

it("starts at Applied for a brand-new application", () => {
  const { current, steps } = stageSteps({ reached: ["APPLIED"], events: [] });
  expect(current).toBe(0);
  expect(steps.filter((s) => s.reached)).toHaveLength(1);
});
