import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { WorkspaceNavigation } from "../../components/shell/AppShell";

it("preserves workspace and profile routes without duplicate selected pages", () => {
  const html = renderToStaticMarkup(createElement(WorkspaceNavigation, { pathname: "/jobs/123/fit" }));
  expect(html.match(/aria-current="page"/g)).toHaveLength(1);
  for (const path of ["/", "/jobs", "/applications", "/candidate", "/profile", "/education", "/employment", "/work-authorization", "/preferences", "/skills", "/projects", "/resumes", "/alerts", "/jobs?view=saved"]) {
    expect(html).toContain(`href="${path}"`);
  }
});

it("labels the profile navigation and selects Home only for the home route", () => {
  const html = renderToStaticMarkup(createElement(WorkspaceNavigation, { pathname: "/" }));
  expect(html).toContain('class="nav-caption">Workspace</p>');
  for (const group of ["Edit profile", "More"]) expect(html).toContain(`>${group} `);
  expect(html).toContain('aria-label="Workspace"');
  expect(html.match(/aria-current="page"/g)).toHaveLength(1);
});

it("keeps the daily pages on top and shows Needs review only to the operator", () => {
  const html = renderToStaticMarkup(createElement(WorkspaceNavigation, { pathname: "/" }));
  const primary = html.split('class="nav-section"')[0];
  for (const label of ["Home", "Automation", "Jobs", "Applications"]) expect(primary).toContain(`<span>${label}</span>`);
  for (const label of ["Analytics", "Candidate profile"]) expect(primary).not.toContain(`<span>${label}</span>`);
  expect(html).not.toContain('href="/needs-review"');
  const operator = renderToStaticMarkup(createElement(WorkspaceNavigation, { pathname: "/needs-review", showNeedsReview: true }));
  expect(operator).toContain('href="/needs-review"');
  expect(operator.match(/aria-current="page"/g)).toHaveLength(1);
});
