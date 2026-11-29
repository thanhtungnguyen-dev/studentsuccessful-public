"use client";

import { ProfileUpdates } from "./ProfileUpdates";
import { AutomationReadiness } from "./AutomationReadiness";
import { SkillsToLearn } from "./SkillsToLearn";

/** Home ("Today"): what is waiting for you, anything to fix, and the skills open jobs ask for. */
export function Dashboard() {
  return <div className="dashboard-overview">
    <AutomationReadiness />
    <ProfileUpdates />
    <SkillsToLearn />
  </div>;
}
