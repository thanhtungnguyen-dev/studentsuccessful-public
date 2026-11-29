import { createElement as h } from "react";
import { renderToStaticMarkup as render } from "react-dom/server";
import { expect, it } from "vitest";

import { JobFreshness } from "../../components/jobs/JobsPage";
import type { PublicJob } from "../api/client";

const job = (lifecycle: string) => ({ lifecycle, unseen: false, posted_at: "2026-10-01T00:00:00Z", first_seen_at: "2026-10-01T00:00:00Z" }) as unknown as PublicJob;

it("says when a listed job was missing from its source at the last check", () => {
  expect(render(h(JobFreshness, { job: job("STALE") }))).toContain("Not on the employer&#x27;s listing at last check · ");
  expect(render(h(JobFreshness, { job: job("ACTIVE") }))).not.toContain("listing at last check");
});
