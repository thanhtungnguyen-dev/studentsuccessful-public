"use client";

import { useEffect, useState } from "react";
import { Check, FilePenLine, Search, ShieldCheck } from "lucide-react";

/**
 * The landing's one signature moment: a real role moves through the daily flow
 * (found on the official page → resume and cover letter prepared → waiting for
 * the student's approval). It loops slowly while visible; with reduced motion it
 * shows the final, approved-ready state and never moves.
 */
const STEPS = [
  { key: "found", label: "Found on the employer's page", icon: Search },
  { key: "prepared", label: "Resume and cover letter prepared", icon: FilePenLine },
  { key: "ready", label: "Waiting for your approval", icon: ShieldCheck },
] as const;

const ROLES = [
  { company: "Kepler Communications", title: "Software Engineering Intern", meta: "Toronto, ON", term: "January 2027" },
  { company: "Clio", title: "Software Developer Co-op", meta: "Burnaby, BC", term: "Winter 2027" },
  { company: "Atlassian", title: "Software Engineer Intern", meta: "Remote in Canada", term: "2027" },
];

export function HeroPipeline() {
  // One counter drives both: three steps per role, then the next role.
  const [tick, setTick] = useState(STEPS.length - 1);
  const step = tick % STEPS.length;
  const role = Math.floor(tick / STEPS.length) % ROLES.length;

  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (reduce.matches) return;
    setTick(0);
    let visible = true;
    const node = document.querySelector(".ssp-pipeline");
    const io = node
      ? new IntersectionObserver(([entry]) => { visible = Boolean(entry?.isIntersecting); })
      : null;
    if (node && io) io.observe(node);
    const timer = window.setInterval(() => {
      if (!visible || document.hidden) return;
      setTick((t) => t + 1);
    }, 2200);
    return () => {
      window.clearInterval(timer);
      io?.disconnect();
    };
  }, []);

  const current = ROLES[role];

  return (
    <div className="ssp-pipeline" aria-label="How one role moves through your day">
      <div className="ssp-window">
        <div className="ssp-window-bar" aria-hidden="true">
          <span /><span /><span />
          <small>Today in your workspace</small>
        </div>
        <div className="ssp-role" key={role}>
          <div className="ssp-role-mark" aria-hidden="true">{current.company.charAt(0)}</div>
          <div>
            <strong>{current.title}</strong>
            <span>{current.company}, {current.meta}</span>
          </div>
          <span className="ssp-term">{current.term}</span>
        </div>
        <ol className="ssp-steps">
          {STEPS.map(({ key, label, icon: Icon }, index) => {
            const state = index < step ? "done" : index === step ? "active" : "next";
            return (
              <li key={key} data-state={state}>
                <span className="ssp-step-icon" aria-hidden="true">
                  {state === "done" ? <Check size={15} strokeWidth={2.5} /> : <Icon size={15} />}
                </span>
                <span>{label}</span>
              </li>
            );
          })}
        </ol>
        <div className="ssp-approve" data-ready={step === STEPS.length - 1}>
          <span>You review the filled form, then send it with one click.</span>
          <span className="ssp-approve-button" aria-hidden="true">Approve and submit</span>
        </div>
      </div>
    </div>
  );
}
