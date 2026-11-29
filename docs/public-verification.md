# Public portfolio verification

The public edition never deploys to the existing product. Its CI uses a fresh runner, fictional data, a disposable PostgreSQL 16 service, read-only repository access and no production secrets.

## Verified on November 29, 2026

**All five CI jobs passed** in [run 46255386636](https://github.com/thanhtungnguyen-dev/studentsuccessful-public/actions/runs/46255386636), commit `a5118af15d785760e650e9649ab030ec989d3aa9`.

| Gate | Evidence |
| --- | --- |
| Source structure | 257 Python files parsed; 0 unresolved absolute backend imports; 0 structural errors. |
| Schema | 41 revisions, one root, one head; migrations applied by the disposable PostgreSQL 16 integration fixture. |
| Backend offline | 304 passed. |
| PostgreSQL integration | 11 passed. |
| Frontend | Clean npm install, TypeScript, ESLint, 226 Vitest tests and production build passed; 25/25 static pages generated. |
| Browser | 3 Playwright smoke tests passed: desktop workspace, mobile navigation, demo login privacy. The desktop workflow issued no /api/v1 requests. |
| Public Git history | Gitleaks scanned 73 commits; no detected leaks. |
| Dependency audit | 0 reported npm findings (complete and runtime trees); pip-audit reported no known vulnerabilities. |

**544 test cases passed** across the separate offline, integration, Vitest and Playwright suites. Counts apply to this public revision, not the private system. Third-party deprecation warnings remain; they did not fail the checks.

## What changed

The initial audit found 18 npm dependency findings and 28 Python findings across four packages. The public edition updated Next.js, its related lint tooling, the affected transitive dependencies and four Python pins. The candidate lock was generated using npm 11.6.2 without force or bypassing peer dependency checks. The committed lock passed a clean install and the complete CI workflow. The previous [run 46254601701](https://github.com/thanhtungnguyen-dev/studentsuccessful-public/actions/runs/46254601701) preserves evidence of the initial findings.

## Reproduce the checks

Follow the [developer guide](developer-guide.md) for local commands. The CI configuration is [portfolio-checks.yml](../.github/workflows/portfolio-checks.yml). For later changes, check the [current CI status](https://github.com/thanhtungnguyen-dev/studentsuccessful-public/actions/workflows/portfolio-checks.yml).

## Remaining boundaries

The source checker is structural, and dependency/secret scanners only detect issues in their databases or rules. The browser tests cover representative sample workflows, not every screen or browser. No claim is made about production deployment, complete security, accessibility compliance, load capacity or hiring outcomes. Private operational services are intentionally not exercised. Independent review of later revisions and continued monitoring remain necessary.
