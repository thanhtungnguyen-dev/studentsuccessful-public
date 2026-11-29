# StudentSuccessful

A full-stack student career workspace for internship discovery, application tracking, resume management, and evidence-grounded career preparation.

**[Explore StudentSuccessful on Vercel](https://studentsuccessful.vercel.app/)** — use the demo entry on the live product when available. This portfolio shares the existing product link; it is not a second deployment.

## What the product does

- Discover and organize internships, co-ops and early-career roles.
- Normalize job records and evaluate eligibility using structured rules and evidence.
- Analyze candidate fit, skills and resume alignment, and prepare application materials for human review.
- Track application stages and progress in a unified dashboard.

## Architecture

```mermaid
flowchart LR
    UI[Next.js / React dashboard] --> API[FastAPI / typed API]
    API --> DB[(PostgreSQL)]
    ATS[Job discovery sources] --> Rules[Normalize / deduplicate / eligibility]
    Rules --> DB
    API --> Prep[Evidence-grounded preparation]
    Prep --> Review[Human review]
    Review --> Tracker[Application tracker]
```

- **Frontend:** Next.js, TypeScript, React, responsive layouts, typed API client, browser-local sample-data demo.
- **Backend architecture:** FastAPI, SQLAlchemy, PostgreSQL and Alembic, with modular ingestion and analysis services.
- **Quality:** Vitest tests, generated OpenAPI types, and dedicated backend test suites in the original project. This public snapshot has not yet passed a fresh build or full regression run.

## Explore the public frontend

Prerequisites: Node.js 22 (at least 22.13). From the repository root:

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:3000/demo. Demo mode defaults to fictional data persisted in the local browser. Use sample information only. No production account, database credentials, or external agent connection is required. These setup steps reflect the restored manifests; successful installation and end-to-end execution are pending verification.

For development checks:

```bash
npm run type-check
npm run lint
npm test
npm run build
```

## Engineering documentation

- [System architecture](docs/architecture.md)
- [Domain model](docs/domain-model.md)
- [Fit analysis](docs/fit-analysis.md)
- [Analytics](docs/analytics.md)
- [Public verification checklist](docs/public-verification.md)

These documents describe the original product architecture; the public snapshot intentionally omits certain live integrations.

## Public edition scope

The public repository is a disconnected source portfolio, not a production mirror. It contains the frontend, fictional demo adapters, API schemas, persistence models, repositories, selected API routes, core services and selected regression tests. The original migration revision set and a local-only API entrypoint are included. Some integration services and live routes are deliberately omitted or unmounted. Independent build, migration and regression execution remain pending. Production deployment configuration, private data, job bridge/inbox wiring and operational history are excluded.

The existing Vercel product is maintained separately. The local demo uses browser storage, disables API proxying by default, and does not need a database. If local backend mode is explicitly enabled, proxy destinations are restricted to loopback. The public backend configuration rejects production and live automation; database targets must use loopback, a dedicated studentsuccessful_demo database (or a studentsuccessful_demo_ prefixed database), and no URL query overrides. Alembic applies the same guard to explicit URLs and supplied connections. These controls are not a substitute for an independent security audit.

### Selected backend regression tests

From the repository root, with an isolated Python environment:

```bash
python -m pip install -r backend/requirements.txt
python scripts/check_portfolio_source.py
python -m pytest backend/tests/test_portfolio_database_isolation.py backend/tests/test_resume_parser.py backend/tests/test_phase4_eligibility_v6.py backend/tests/test_phase4_eligibility_v6_scope.py backend/tests/test_phase4_positive_undergraduate.py backend/tests/test_description_condense.py
```

The isolated database guard passed 9/9 tests using hash-matched source files. The remaining suites and structural checker have not yet been run on a complete checkout. See the verification checklist for scope and limitations.

## Security and licensing

Report suspected exposure privately to the repository owner. Do not post credentials or personal data in issues. See [SECURITY.md](SECURITY.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). No new open-source license is granted by this snapshot; third-party material retains its original terms.
