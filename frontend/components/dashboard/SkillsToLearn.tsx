"use client";

import { useEffect, useState } from "react";
import { apiClient, type SkillsToLearn as Data } from "../../lib/api/client";

/** What to learn next: skills many open jobs ask for that are not on your profile yet. */
export function SkillsToLearn() {
  const [data, setData] = useState<Data | null>(null);
  useEffect(() => {
    let active = true;
    apiClient.getSkillsToLearn().then((value) => { if (active) setData(value); }).catch(() => {});
    return () => { active = false; };
  }, []);
  if (!data || !data.items.length) return null;
  const total = Math.max(1, data.total_jobs);
  return (
    <section className="skills-to-learn" aria-labelledby="skills-to-learn-title">
      <header>
        <h2 id="skills-to-learn-title">Skills to learn</h2>
        <p>From {data.total_jobs} open jobs</p>
      </header>
      <ol>
        {data.items.map((item, index) => {
          const share = Math.round((item.jobs / total) * 100);
          return (
            <li key={item.skill} data-top={index < 3 || undefined}>
              <span className="skill-rank" aria-hidden="true">{index + 1}</span>
              <div className="skill-body">
                <div className="skill-line">
                  <span className="skill-name">{item.skill}</span>
                  <span className="skill-count"><strong>{item.jobs}</strong> jobs · {share}%</span>
                </div>
                <span className="skill-bar" aria-hidden="true"><span style={{ width: `${Math.max(4, share)}%` }} /></span>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
