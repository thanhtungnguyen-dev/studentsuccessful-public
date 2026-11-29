# Public portfolio verification

The public edition never deploys to the existing product. Its CI uses a fresh runner, fictional data, a disposable PostgreSQL 16 service, read-only repository access and no production secrets.

## Recorded results — November 29, 2026

| Gate | Evidence |
| --- | --- |
| Source structure | 256 Python files parsed; no unresolved absolute backend imports or structural errors. |
| Schema | 41 revisions, one root and one head; integration tests applied migrations to PostgreSQL 16. |
| Backend offline | 290 passed. |
| PostgreSQL integration | 11 passed (separate opt-in run). |
| Frontend | Clean install, TypeScript, ESLint, 226 Vitest tests and production build passed. |
| Browser | 2 Playwright smoke tests passed on desktop and mobile; sample workflow issued no /api/v1 requests. |
| Public Git history | Gitleaks scanned 69 commits with no detected leaks. |
| Dependency audit | Initial audit reported 18 npm dependency findings and 28 Python findings across four packages. Four Python pins were patched and re-audited with no known vulnerabilities reported. The reviewed frontend lock candidate reported zero npm findings. |

The functional and history results above are from [CI run 46254601701](https://github.com/thanhtungnguyen-dev/studentsuccessful-public/actions/runs/46254601701) (commit `d8e2091`). The Python re-audit was recorded in [run 46254854288](https://github.com/thanhtungnguyen-dev/studentsuccessful-public/actions/runs/46254854288); the frontend dependency candidate was generated and audited in [run 46255104585](https://github.com/thanhtungnguyen-dev/studentsuccessful-public/actions/runs/46255104585). These are historical results, not a guarantee that a subsequent commit passes. The [current CI workflow](https://github.com/thanhtungnguyen-dev/studentsuccessful-public/actions/workflows/portfolio-checks.yml) verifies the merged state.

## Reproduce the checks

Follow the [developer guide](developer-guide.md) for local commands. The CI configuration is [portfolio-checks.yml](../.github/workflows/portfolio-checks.yml).

## Remaining boundaries

The source checker is structural, and dependency/secret scanners only detect issues in their databases or rules. The browser tests cover representative sample workflows, not every screen or browser. No claim is made about production deployment, complete security, accessibility compliance, load capacity or hiring outcomes. Private operational services are intentionally not exercised.
