"use client";

import { useEffect, useState } from "react";

import { apiClient, type ApplicationStages as StageHistory } from "../../lib/api/client";

type StageEvent = StageHistory["events"][number];

const LABELS: Record<string, string> = {
  APPLIED: "Applied",
  OA: "Assessment",
  RECRUITER_SCREEN: "Recruiter screen",
  INTERVIEW_UNKNOWN: "Interview",
  R1: "Round 1",
  R2: "Round 2",
  R3_PLUS: "Final rounds",
  OFFER: "Offer",
  REJECTION: "Rejected",
};
// Always shown so progress reads the same on every card; the others appear only once reached.
const CORE = ["APPLIED", "R1", "R2", "OFFER"];
const ORDER = ["APPLIED", "OA", "RECRUITER_SCREEN", "INTERVIEW_UNKNOWN", "R1", "R2", "R3_PLUS", "OFFER"];

export type StageStep = { stage: string; label: string; reached: boolean; events: StageEvent[] };

/** Steps to draw for one application, in pipeline order, from its recorded stage history. */
export function stageSteps(history: Pick<StageHistory, "reached" | "events">): { steps: StageStep[]; current: number; rejection: StageEvent | null } {
  const reached = new Set(history.reached);
  const shown = ORDER.filter((stage) => CORE.includes(stage) || reached.has(stage))
    // A round that was never recorded precisely replaces "Round 1" rather than sitting beside it.
    .filter((stage) => !(stage === "R1" && reached.has("INTERVIEW_UNKNOWN") && !reached.has("R1")));
  const steps = shown.map((stage) => ({
    stage, label: LABELS[stage] ?? stage, reached: reached.has(stage),
    events: history.events.filter((event) => event.stage === stage),
  }));
  const current = steps.reduce((last, step, index) => (step.reached ? index : last), 0);
  const rejection = [...history.events].reverse().find((event) => event.stage === "REJECTION") ?? null;
  return { steps, current, rejection };
}

function when(value: string): string {
  return new Intl.DateTimeFormat("en", { month: "short", day: "numeric", year: "numeric" }).format(new Date(value));
}

export function StageTimeline({ history }: { history: Pick<StageHistory, "reached" | "events"> }) {
  const { steps, current, rejection } = stageSteps(history);
  const [selected, setSelected] = useState(current);
  useEffect(() => { setSelected(current); }, [current]);
  const progress = steps.length > 1 ? current / (steps.length - 1) : 0;
  const open = steps[selected];
  return (
    <section className="stage-timeline" aria-label="Interview progress">
      <div className="stage-track" style={{ ["--stage-progress" as string]: String(progress), ["--stage-count" as string]: String(steps.length) }}>
        <span className="stage-track-fill" aria-hidden="true" />
        <ol>
          {steps.map((step, index) => (
            <li key={step.stage}>
              <button type="button" className="stage-step" data-reached={step.reached} aria-pressed={selected === index}
                onClick={() => setSelected(index)}>
                <span className="stage-dot" aria-hidden="true" />
                <span className="stage-label">{step.label}</span>
              </button>
            </li>
          ))}
        </ol>
      </div>
      {rejection ? (
        <p className="stage-rejection">Rejected {rejection.rejection_stage ? `after ${LABELS[rejection.rejection_stage.replace("AFTER_", "")] ?? rejection.rejection_stage}` : ""} · {when(rejection.occurred_at)}</p>
      ) : null}
      <div className="stage-detail" key={open?.stage} role="region" aria-live="polite" aria-label={`${open?.label ?? ""} details`}>
        {open && open.events.length ? (
          <ul>
            {open.events.map((event) => (
              <li key={event.id}>
                <strong>{when(event.occurred_at)}</strong>
                <span className="muted"> · {event.source === "EMAIL" ? "from a recruiting email" : event.source === "MANUAL" ? "you recorded it" : event.source.toLowerCase()}</span>
                {event.note ? <p>{event.note}</p> : null}
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">{open?.reached ? "Reached; no details recorded." : "Not reached yet. Accepted email updates move this forward."}</p>
        )}
      </div>
    </section>
  );
}

/** Loads one application's stage history; quiet when it cannot (the status above still shows). */
export function ApplicationStages({ applicationId }: { applicationId: string }) {
  const [history, setHistory] = useState<StageHistory | null>(null);
  useEffect(() => {
    let active = true;
    apiClient.getApplicationStages(applicationId).then((next) => { if (active) setHistory(next); }).catch(() => {});
    return () => { active = false; };
  }, [applicationId]);
  return history ? <StageTimeline history={history} /> : <div className="stage-timeline stage-timeline-loading" aria-hidden="true" />;
}
