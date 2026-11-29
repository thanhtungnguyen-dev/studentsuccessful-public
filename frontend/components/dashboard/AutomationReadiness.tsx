"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, CircleAlert } from "lucide-react";

import { apiClient, type AutomationReadiness as Readiness } from "../../lib/api/client";
import { groupQueue, type QueueGroupKey } from "../../lib/automation/groups";
import { isDemoModeEnabled } from "../../lib/demo/config";

/** Home: is the daily automation running, and if not, the one thing to fix next. */
export function AutomationReadiness() {
  const [data, setData] = useState<Readiness | null>(null);
  const [counts, setCounts] = useState<Partial<Record<QueueGroupKey, number>>>({});

  useEffect(() => {
    if (isDemoModeEnabled()) return;
    let active = true;
    const load = () => {
      void apiClient.getAutomationReadiness().then((value) => { if (active) setData(value); }).catch(() => {});
      void apiClient.listAutomationQueue().then((queue) => {
        if (active) setCounts(Object.fromEntries(groupQueue(queue).map((group) => [group.key, group.items.length])));
      }).catch(() => {});
    };
    void load();
    // Accepting a profile update (or any step) refreshes the status without a reload.
    window.addEventListener("ss:automation-changed", load);
    return () => { active = false; window.removeEventListener("ss:automation-changed", load); };
  }, []);

  if (!data) return null;
  const blocking = data.checks.filter((check) => !check.ok);
  const todo = ([
    ["approve", counts.approve ?? 0, "ready for your approval"],
    ["finish", counts.finish ?? 0, "to finish in your browser"],
    ["apply", counts.apply ?? 0, "to apply yourself (files ready)"],
  ] as const).filter(([, count]) => count > 0);
  const row = (check: Readiness["checks"][number]) => (
    <li key={check.key} data-ok={check.ok}>
      {check.ok
        ? <CheckCircle2 size={18} aria-hidden="true" />
        : <CircleAlert size={18} aria-hidden="true" />}
      <div>
        <strong>{check.label}</strong>
        <span className="sr-only">{check.ok ? " (done)" : " (needs attention)"}</span>
        <p>{check.detail}</p>
      </div>
      {!check.ok && check.action_href ? (
        <Link className="secondary" href={check.action_href}>Fix</Link>
      ) : null}
    </li>
  );

  return (
    <section className="auth-card dashboard-card automation-readiness" aria-labelledby="readiness-heading"
      data-ready={data.ready}>
      <header className="readiness-head">
        <div>
          <h2 id="readiness-heading">{todo.length ? "Waiting for you" : data.ready ? "All caught up. Automation is running." : "Fix this to start applying"}</h2>
        </div>
        {data.awaiting_approval > 0 ? (
          <Link className="primary" href="/automation">
            Review {data.awaiting_approval} ready to send <ArrowRight size={16} aria-hidden="true" />
          </Link>
        ) : null}
      </header>
      {todo.length ? (
        <ul className="today-actions" aria-label="Waiting for you">
          {todo.map(([key, count, label]) => (
            <li key={key} data-group={key}>
              <Link href={`/automation#queue-${key}`}>
                <strong>{count}</strong> <span>{label}</span> <ArrowRight size={15} aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
      {blocking.length ? (
        <ul className="readiness-list">{blocking.map(row)}</ul>
      ) : null}
    </section>
  );
}
