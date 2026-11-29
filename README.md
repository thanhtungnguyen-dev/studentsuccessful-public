<div align="center">
  <img src="frontend/public/brand/studentsuccessful-horizontal-transparent.png" alt="StudentSuccessful" width="300" />
  <h1>StudentSuccessful</h1>
  <p><strong>A student career workspace that turns scattered job listings into actionable, evidence-driven opportunities.</strong></p>
  <p>
    <a href="https://studentsuccessful.vercel.app/"><strong>Live product</strong></a> ·
    <a href="#system-design">Architecture</a> ·
    <a href="#engineering-journey">Engineering journey</a> ·
    <a href="#why-this-tech-stack">Tech stack</a> ·
    <a href="#run-locally">Local setup</a>
  </p>
  <img alt="Next.js" src="https://img.shields.io/badge/Next.js-Frontend-171717?style=flat-square" />
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-3178C6?style=flat-square" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-008D83?style=flat-square" />
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square" />
</div>

---

## Why I built StudentSuccessful

As a student, searching across career pages, checking eligibility, tailoring resumes and tracking applications quickly becomes repetitive. A job titled “Software Intern” may be closed, duplicated or intended for a different degree level.

I wanted one workspace that reduces this manual work while keeping the student in control of important decisions.

| Discover | Understand | Prepare & track |
| --- | --- | --- |
| Find and verify relevant opportunities. | Compare job requirements with recorded skills and experience. | Prepare evidence-grounded resumes, review drafts and track applications. |

## System design

A **modular monolith** separates the dashboard, API, business rules and persistence. Background discovery prepares job data independently, so a user's search does not have to wait for employer websites.

```mermaid
flowchart TB
    subgraph DISC["01 · Background discovery"]
        direction LR
        A["Career pages / ATS<br/>Discovery agents"] --> B["Adapters<br/>Normalize + deduplicate"]
        B --> C["Versioned rules<br/>Eligibility + freshness"]
        C -->|"Uncertain"| Q["Verification / review"]
        Q -.->|"New evidence"| C
    end
    C -->|"Verified for publication"| DB[("PostgreSQL<br/>Jobs + user records")]
    subgraph APP["02 · Interactive application"]
        direction LR
        U["Browser<br/>Next.js dashboard"] <-->|"HTTPS / JSON"| API["FastAPI<br/>Auth + validation"]
        API <--> S["Services<br/>Business rules"]
        S <--> R["Repositories<br/>SQLAlchemy"]
    end
    R <--> DB
    S --> F["Fit + resume preparation"]
    F --> H["Student review"]
    classDef source fill:#E0F2FE,stroke:#0284C7,color:#0C4A6E
    classDef logic fill:#EEF2FF,stroke:#6366F1,color:#312E81
    classDef store fill:#DCFCE7,stroke:#16A34A,color:#14532D,stroke-width:2px
    classDef review fill:#FEF3C7,stroke:#D97706,color:#78350F
    class A,U source
    class B,C,API,S,R,F logic
    class DB store
    class Q,H review
```

| Layer | Responsibility |
| --- | --- |
| Frontend | Display data, manage filters and send typed requests. |
| API | Authenticate, validate inputs and return structured responses. |
| Services & rules | Make business decisions, analyze fit and coordinate workflows. |
| Repositories & database | Query and persist related job, profile, resume and application records. |

The diagram describes the product architecture. The public snapshot uses a fictional local demo by default; live integrations are not mounted in its backend.

### One complete cycle

Consider an illustrative **Software Engineering Intern — Toronto — Summer 2027** posting.

```mermaid
sequenceDiagram
    participant E as Employer / ATS
    participant W as Discovery pipeline
    participant D as PostgreSQL
    participant U as Student / Next.js
    participant A as FastAPI
    W->>E: HTTPS GET public posting
    E-->>W: HTML or JSON
    Note over W: Normalize, deduplicate, evaluate rules
    W->>D: Store canonical job and evidence
    U->>A: GET /api/v1/jobs?keyword=software
    Note over A: Validate query and session
    A->>D: Filter published jobs, paginate
    D-->>A: Matching records
    A-->>U: 200 OK + JSON
    Note over U: Render job cards
    U->>A: GET /api/v1/jobs/{id}/fit
    A->>D: Read requirements + owned skills
    D-->>A: Recorded evidence
    A-->>U: Matched / missing / unknown
```

The backend returns a page of jobs (`items`, `page`, `page_size`, `total`, `total_pages`), rather than downloading the entire database. Invalid filters return a validation error; missing authentication is rejected. A failed source check does not automatically mean a job is closed.

Code: [jobs API](backend/app/api/job.py) · [job repository](backend/app/repositories/job.py) · [fit service](backend/app/services/fit.py).

## Core logic — eligibility and evidence

The rule engine separates job eligibility from the freshness of official evidence. It does not treat missing information as positive proof.

```mermaid
flowchart LR
    J["Normalized job"] --> R{"Role, location,<br/>term, career stage"}
    R -->|"Ineligible"| X["Exclude"]
    R -->|"Unclear"| V["Verify"]
    R -->|"Eligible"| F{"Fresh official<br/>evidence?"}
    F -->|"Yes"| P["Publish"]
    F -->|"No"| V
    classDef good fill:#DCFCE7,stroke:#16A34A,color:#14532D
    classDef wait fill:#FEF3C7,stroke:#D97706,color:#78350F
    classDef bad fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
    class P good
    class V wait
    class X bad
```

Fit analysis separately compares exact catalog skill IDs with recorded candidate evidence. Missing evidence is not proof of inability; unknown education or eligibility requirements remain unknown. Resume tailoring checks proposed wording against source facts before review.

## Engineering journey

Three product/data challenges and two programming challenges illustrate the design reflected in the implementation. The reasoning below is retrospective where development history is not documented.

### 01 · Inconsistent and duplicate job listings

**Problem:** Different ATS platforms use different field names and identifiers. One vacancy may appear multiple times.

**Reasoning → refinement:** A common schema simplifies processing, but matching titles alone can merge unrelated vacancies. Introduce source-aware identity and retain observations.

**Solution:** Adapters normalize records into a shared DTO; canonical identity and ingestion services reconcile repeat observations.

**Remaining work:** Ambiguous matches and new source formats still need reviewed fixtures and coverage improvements.

[Adapters](backend/app/ingestion/adapters.py) · [Identity](backend/app/ingestion/identity_v3.py) · [Canonical jobs](backend/app/services/canonical_jobs.py)

### 02 · Eligibility rules can accept or reject the wrong jobs

**Problem:** Keyword matching cannot reliably establish whether a technical student role meets the target market and term.

**Reasoning → refinement:** Split the decision into explicit gates. Separate missing evidence from rejection. Policy v9 widened the technical-role gate without dropping other eligibility requirements.

**Solution:** Versioned rules and a separate freshness/publication gate determine whether a posting can appear in the eligible feed.

**Remaining work:** Measure false positives and false negatives using reviewed examples; improve evidence extraction rather than weakening verification.

[Eligibility v9](backend/app/ingestion/eligibility_v9.py) · [Publication](backend/app/ingestion/publication.py)

### 03 · Resume tailoring must preserve the truth

**Problem:** Matching job keywords can introduce skills or achievements the candidate never claimed.

**Reasoning → refinement:** Treat recorded candidate facts as the source of truth. Separate wording generation from validation.

**Solution:** A FactBook supplies evidence; TruthGuard checks cited facts, numbers and skill terms, rejecting or falling back from unsupported proposals. Human review remains important.

**Remaining work:** Exact matching misses semantic relationships, and heuristic checks cannot guarantee every claim. Improve evaluation while preserving provenance.

[FactBook](backend/app/services/tailoring/factbook.py) · [TruthGuard](backend/app/services/tailoring/guard.py)

### 04 · Database and file storage consistency

**Problem:** A resume upload can succeed in storage while the database insert fails. PostgreSQL rollback cannot undo a file write.

**Reasoning → refinement:** Use explicit transaction boundaries and separate compensation for storage operations.

**Solution:** The service saves a uniquely keyed file, commits metadata through a Unit of Work, and attempts cleanup on failure. Deletion commits metadata removal before best-effort file cleanup.

**Remaining work:** Process crashes, uncertain commits and failed cleanup remain possible; reconciliation and retryable cleanup are future improvements.

[Resume service](backend/app/services/resume.py) · [Unit of Work](backend/app/core/unit_of_work.py)

### 05 · Out-of-order HTTP responses

**Problem:** A slow search for software jobs can overwrite the results of a newer search for data jobs.

**Reasoning → refinement:** Tie requests to the current view rather than assuming responses arrive in order. Distinguish intentional cancellation from network failure.

**Solution:** React effect cleanup cancels obsolete requests using AbortController. An active-state guard prevents stale results from updating the UI; timeouts bound the client wait.

**Remaining work:** Client cancellation does not guarantee server work stops. Test out-of-order responses end to end and measure whether debouncing or deduplication is useful.

[Jobs page](frontend/components/jobs/JobsPage.tsx) · [Cancellation tests](frontend/lib/jobs/request-cancellation.test.ts)

## Why this tech stack?

The priorities are maintainability, reliable data, understandable rules and low operational complexity. Alternatives below are engineering comparisons, not claims of completed benchmarks.

| Selected | Why it fits | Trade-off | Alternative considered in analysis |
| --- | --- | --- | --- |
| Next.js + React + TypeScript | Routed dashboard, reusable UI, typed API contracts | Framework complexity; types do not validate runtime inputs | React + Vite: lighter, but routing and proxy setup need separate decisions |
| Tailwind CSS | Shared responsive layout conventions | Utility-heavy markup | CSS Modules: isolated styles, more separate definitions |
| Python + FastAPI + Pydantic | Validated REST endpoints, text processing, rule engine and generated OpenAPI | Two language ecosystems; CPU-heavy work still needs care | NestJS: shared TypeScript; Django: mature admin and ORM, more framework conventions |
| PostgreSQL | Relationships, constraints, transactions and flexible queries | Connection limits, migration and index tuning | MongoDB: flexible documents, more relational modeling work; SQLite: simple local setup, limited writer concurrency |
| SQLAlchemy + Alembic | Python persistence, explicit transactions, versioned schema | ORM overhead; SQL plans still need inspection | Raw SQL: precise control, more mapping; Prisma: strong TypeScript tooling, different backend stack |
| REST + JSON | Predictable resources and straightforward debugging | Multiple calls for some views | GraphQL: flexible field selection, more resolver and query-complexity management |
| Modular monolith | Simpler deployment and debugging with clear boundaries | Shared runtime; future bottlenecks may require extraction | Microservices: independent scaling, more network and consistency complexity |
| Deterministic rules | Explainable decisions, reproducibility, no required model call | Rules need ongoing calibration | LLM-only decisions: flexible language interpretation, variable outputs and cost |
| Managed hosting | Less infrastructure administration | Quotas, connection limits, provider dependencies | Self-hosting: more control, more operational work |

[Detailed technology comparisons and engineering notes](docs/engineering-notes.md)

## Reliability, testing & direction

| Area | Implemented design | Next improvement |
| --- | --- | --- |
| Data quality | Versioned rules, source evidence and publication checks | Reviewed precision/recall dataset and stronger source coverage |
| Reliability | Transactions, request cancellation, bounded timeouts | Failure recovery tests and storage reconciliation |
| Security | Authenticated API, CSRF checks, owner-scoped records; public database isolation guard | Independent dependency and history audit |
| Quality | Pytest and Vitest suites; Playwright tooling | Reproducible builds, full regression and browser testing |

The public snapshot contains 41 migration revisions and selected regression suites. The existing [verification record](docs/public-verification.md) reports a limited isolated database-guard check; full public build, migration, regression and security verification remain pending. No performance or hiring-outcome claims are made.

**Direction:** improve job coverage and decision accuracy first, then measure reliability and query performance before introducing more infrastructure.

## Run locally

The existing [Vercel product](https://studentsuccessful.vercel.app/) is maintained separately. No second deployment is required.

For the browser-local fictional demo, use Node.js 22 (22.13 or newer within major version 22):

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:3000/demo`. No production account or database is required. Installation and end-to-end execution of this snapshot still need independent verification.

<details>
<summary>Development checks</summary>

From `frontend/`:

```bash
npm run type-check
npm run lint
npm test
npm run build
```

From the repository root, in an isolated Python environment:

```bash
python -m pip install -r backend/requirements.txt
python scripts/check_portfolio_source.py
python -m pytest backend/tests/test_portfolio_database_isolation.py backend/tests/test_resume_parser.py backend/tests/test_phase4_eligibility_v6.py backend/tests/test_phase4_eligibility_v6_scope.py backend/tests/test_phase4_positive_undergraduate.py backend/tests/test_description_condense.py
```

The optional API backend is restricted to loopback PostgreSQL and dedicated demo database names. Never use production credentials or infrastructure.

</details>

## Explore the code

| Documentation | Implementation |
| --- | --- |
| [Engineering notes](docs/engineering-notes.md) | [Ingestion & rules](backend/app/ingestion) |
| [Architecture specification (historical)](docs/architecture.md) | [REST API](backend/app/api) · [Services](backend/app/services) |
| [Domain model](docs/domain-model.md) | [Database models](backend/app/models) · [Repositories](backend/app/repositories) |
| [Fit analysis](docs/fit-analysis.md) · [Analytics](docs/analytics.md) | [Frontend](frontend) |
| [Public verification](docs/public-verification.md) | [Backend tests](backend/tests) |

This public source portfolio excludes private operational data and deployment workflows; live integration routes are unmounted. See [Security](SECURITY.md) and [Third-party notices](THIRD_PARTY_NOTICES.md). No new open-source license is granted.

<div align="center">
  <strong>Better data. Explainable decisions. Students in control.</strong>
</div>
