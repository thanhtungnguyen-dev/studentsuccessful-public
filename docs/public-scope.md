# Public edition scope

[Project overview](../README.md) · [Developer guide](developer-guide.md) · [Verification status](public-verification.md)

This repository is a public engineering portfolio, not a deployable mirror of the operational product. The existing live product is maintained separately. Synchronization should preserve useful engineering source while keeping the public runtime disconnected.

| Area | Public edition |
| --- | --- |
| Student workspace | Frontend, fictional browser-local demo, profile, job browsing, fit, resume preparation and manual tracking source. |
| Backend | Local API entrypoint, schemas, domain rules, services, repositories, models and all 41 historical migration revisions. |
| Integrations | Original engineering modules may be retained for review; automation, integrations and operator review pages show a scope notice, not live controls. OAuth, mail and worker routes are not mounted. |
| Data | Fictional demo records and reviewed demo screenshots only; no operational inbox, candidate exports or production datasets are intentionally synchronized. |
| Tests | Offline, disposable PostgreSQL integration, frontend and browser smoke suites; private operational workflows remain excluded. |
| Deployment | Read-only public CI only; no copied production deployment workflows, secrets, deployment settings or worker startup scripts. |

## Intentional differences

- The default frontend uses local sample data; its optional backend proxy is restricted to loopback HTTP.
- The public backend refuses production settings, external integrations and non-demo database targets. Alembic checks explicit database connections too.
- OAuth controls and discovery operator polling are removed from the public interface. Integration pages do not invoke private APIs.
- Local resume storage, generated artifacts, caches and credentials are ignored by Git.
- Public documentation and setup instructions are maintained separately from historical architecture and operational notes.

## Before synchronizing another change

1. Compare paths and blob hashes against the intended private source revision.
2. Review the changed source, test fixtures and assets for credentials, personal data, private repository references and environment-specific settings.
3. Keep public-only restrictions and adapt tests or documentation rather than blindly replacing modified files.
4. Run the structural checker, selected tests, frontend checks and, where possible, isolated integration tests.
5. Review the public diff before publishing. Never import private Git history, production workflows or real operational data.

These controls reduce accidental exposure but are not a guarantee against all secrets, runtime failures or intentional configuration changes. The CI workflow runs history and dependency audits on public revisions; review their current results and limitations before release.
