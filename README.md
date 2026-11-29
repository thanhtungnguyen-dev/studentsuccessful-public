# StudentSuccessful

A full-stack student career workspace for internship discovery, application tracking, resume management, and evidence-grounded career preparation.

**[Live product](https://studentsuccessful.vercel.app/)** (maintained separately from this portfolio repository).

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
````

Open http://localhost:3000/demo. Demo mode defaults to fictional data persisted in the local browser. Use sample information only. No production account, database credentials, or external agent connection is required. These setup steps reflect the restored manifests; successful installation and end-to-end execution are pending verification.

For development checks:

```bash
npm run type-check
npm run lint
npm test
npm run build
```

## Public edition scope

This is a progressively restored, disconnected portfolio source snapshot, not a deployable mirror of the private service. It includes the frontend application, demo data and adapters, selected original backend ingestion, eligibility and analysis modules, dependency manifests and selected tests. The complete API, database migrations, worker implementation, full test suite, and backend setup are still incomplete. Live inboxes, job bridge account wiring, production credentials, operational data, deployment workflows and private Git history are deliberately excluded. The integrations screen is adapted for this edition. Do not use this repository as a production deployment source.

## Security and licensing

Report suspected exposure privately to the repository owner. Do not post credentials or personal data in issues. See [SECURITY.md](SECURITY.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). No new open-source license is granted by this snapshot; third-party material retains its original terms.
