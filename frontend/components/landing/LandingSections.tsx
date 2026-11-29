"use client";

import Link from "next/link";
import { useEffect } from "react";
import { ArrowRight, Plus } from "lucide-react";

/** Lenis wheel smoothing for the public landing only; off with reduced motion. */
export function useLandingSmoothScroll() {
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let frame = 0;
    let destroyed = false;
    let lenis: { raf: (t: number) => void; destroy: () => void } | null = null;
    void import("lenis").then(({ default: Lenis }) => {
      if (destroyed) return;
      lenis = new Lenis({ lerp: 0.1, smoothWheel: true });
      const loop = (time: number) => {
        lenis?.raf(time);
        frame = window.requestAnimationFrame(loop);
      };
      frame = window.requestAnimationFrame(loop);
    });
    return () => {
      destroyed = true;
      window.cancelAnimationFrame(frame);
      lenis?.destroy();
    };
  }, []);
}

const STEPS = [
  {
    title: "Roles come to you",
    body: "Internships, co-ops and new-grad roles in Canada are collected every morning and checked against the employer's own posting. Closed or unverifiable roles never reach your list.",
  },
  {
    title: "Your application is prepared",
    body: "For each role, your resume and cover letter are tailored from the experience you saved. Nothing is invented: every line traces back to your profile.",
  },
  {
    title: "You approve, it's sent",
    body: "The official form is filled and checked. You read it, confirm you can work this term, and send it with one click. Nothing goes out without you.",
  },
];

export function HowItWorks() {
  return (
    <section className="ssp-section ssp-how" id="how" aria-labelledby="ssp-how-title">
      <div className="ssi-container">
        <h2 id="ssp-how-title" className="ssp-section-title">
          From a new posting to a sent application, in three steps.
        </h2>
        <ol className="ssp-how-steps">
          {STEPS.map((step, index) => (
            <li key={step.title}>
              <span className="ssp-how-num" aria-hidden="true">{index + 1}</span>
              <h3>{step.title}</h3>
              <p>{step.body}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

const FAQ = [
  {
    q: "Which roles does it look for?",
    a: "Technical internships, co-ops and new-grad or entry-level roles in Canada starting in 2027 or later: software, AI/ML, data, cloud and systems. Senior, QA-only, help-desk and game-studio roles are left out.",
  },
  {
    q: "Does it apply without asking me?",
    a: "No. Every application waits for your approval of the exact filled form. You can also skip a role or edit anything before you approve.",
  },
  {
    q: "Will my resume say things I didn't do?",
    a: "No. Tailoring only reorders and rewords what is already in your profile, and a checker removes any line it cannot trace back to your experience.",
  },
  {
    q: "What happens with roles it can't verify?",
    a: "They go to a separate review list with the official link and the reason, so you can check them yourself instead of losing them.",
  },
  {
    q: "Where are my personal details kept?",
    a: "In your own account. Job data comes from public employer pages, and nothing personal is ever sent back to them except the application you approve.",
  },
];

export function Faq() {
  return (
    <section className="ssp-section ssp-faq" id="faq" aria-labelledby="ssp-faq-title">
      <div className="ssi-container ssp-faq-grid">
        <div>
          <h2 id="ssp-faq-title" className="ssp-section-title">Questions before you start</h2>
          <p className="ssp-faq-lede">What it does, what it never does, and where your data goes.</p>
        </div>
        <div className="ssp-faq-list">
          {FAQ.map((item) => (
            <details key={item.q}>
              <summary>
                <span>{item.q}</span>
                <Plus size={18} aria-hidden="true" />
              </summary>
              <p>{item.a}</p>
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}

export function ClosingCta({ href, label, onEnter }: {
  href: string;
  label: string;
  onEnter: (e: React.MouseEvent<HTMLAnchorElement>) => void;
}) {
  return (
    <section className="ssp-closing" id="get-started" aria-labelledby="ssp-closing-title">
      <div className="ssi-container ssp-closing-inner">
        <h2 id="ssp-closing-title">Spend your evenings on interviews, not application forms.</h2>
        <p>Set up your profile once. New roles, prepared applications and one-click approval follow every day.</p>
        <Link className="ssp-closing-button ssi-try-demo-cta" href={href} onClick={onEnter}>
          {label} <ArrowRight size={18} aria-hidden="true" />
        </Link>
      </div>
    </section>
  );
}
