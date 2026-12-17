<div align="center">
  <img src="frontend/public/brand/studentsuccessful-horizontal-transparent.png" alt="StudentSuccessful" width="300" />
  <h1>StudentSuccessful</h1>
  <p><strong>A student career workspace that turns scattered job listings into actionable, evidence-driven opportunities.</strong></p>

  <p><a href="https://studentsuccessful.vercel.app/"><img src="https://img.shields.io/badge/Launch_Live_Demo-studentsuccessful.vercel.app-0F766E?style=for-the-badge&logo=vercel&logoColor=white" alt="Launch StudentSuccessful live demo" /></a></p>

  <p>
    <a href="#product-preview">Preview</a> ·
    <a href="#system-design">Architecture</a> ·
    <a href="#core-logic--eligibility-and-evidence">Eligibility Logic</a> ·
    <a href="#engineering-journey">Engineering Journey</a> ·
    <a href="#why-this-tech-stack">Tech Stack</a> ·
    <a href="#run-locally">Local Setup</a>
  </p>

  <p>
    <a href="https://github.com/thanhtungnguyen-dev/studentsuccessful-public/actions/workflows/portfolio-checks.yml"><img alt="Public portfolio checks" src="https://github.com/thanhtungnguyen-dev/studentsuccessful-public/actions/workflows/portfolio-checks.yml/badge.svg" /></a>
    <img alt="Next.js" src="https://img.shields.io/badge/Next.js-Frontend-171717?style=flat-square&logo=nextdotjs&logoColor=white" />
    <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white" />
    <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" />
    <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white" />
    <img alt="Tests" src="https://img.shields.io/badge/Verified_Snapshot-544_Tests_Passing-16A34A?style=flat-square" />
  </p>
</div>

---

## Why I built StudentSuccessful

As a student, searching across career pages, checking eligibility, tailoring resumes and tracking applications quickly becomes repetitive. A job titled “Software Intern” may be closed, duplicated or intended for a different degree level.

I wanted one workspace that reduces this manual work while keeping the student in control of important decisions.

| Discover | Understand | Prepare & track |
| --- | --- | --- |
| Find and verify relevant opportunities. | Compare job requirements with recorded skills and experience. | Prepare evidence-grounded resumes, review drafts and track applications. |

---

## Product preview

<p align="center">
  <a href="docs/screenshots/jobs.jpg"><img src="docs/screenshots/jobs.jpg" alt="Job discovery workspace with filters, opportunity cards and employer details" width="100%" /></a>
</p>

<p align="center"><em>Discover roles, inspect source information and organize opportunities.</em></p>

<table>
  <tr>
    <td width="50%" align="center"><a href="docs/screenshots/fit-analysis.jpg"><img src="docs/screenshots/fit-analysis.jpg" alt="Fit analysis showing recorded evidence and unknown requirements" width="100%" /></a><br /><strong>Evidence-based fit</strong></td>
    <td width="50%" align="center"><a href="docs/screenshots/applications.jpg"><img src="docs/screenshots/applications.jpg" alt="Application tracker with status cards and notes" width="100%" /></a><br /><strong>Application tracking</strong></td>
  </tr>
</table>

<details>
<summary>Landing page and mobile workspace</summary>

<table>
  <tr>
    <td width="72%" align="center" valign="top">
      <a href="docs/screenshots/landing.jpg"><img src="docs/screenshots/landing.jpg" alt="StudentSuccessful landing page" width="100%" /></a><br />
      <strong>Landing page</strong>
    </td>
    <td width="28%" align="center" valign="top">
      <a href="docs/screenshots/mobile-jobs.jpg"><img src="docs/screenshots/mobile-jobs.jpg" alt="Responsive job discovery screen on mobile" width="100%" /></a><br />
      <strong>Mobile workspace</strong>
    </td>
  </tr>
</table>

</details>

<sub>Archived screenshots of the actual fictional-data demo. Listings and application states are examples, not current vacancies or personal application outcomes. Select an image for the full-size view.</sub>

---

## System design

A **modular monolith** separates the dashboard, API, business rules and persistence. Background discovery prepares job data independently, so a user's search does not have to wait for employer websites.

```mermaid
flowchart TB
    subgraph DISC["01 · Background discovery"]
        direction LR
        A["Career pages / ATS<br/>Discovery agents"] --> B["Adapters<br/>Normalize + deduplicate"]
        B --> C["Versioned rules<br/>Eligibility + freshness"]
        C -->|"Uncertain"| Q["Verification / review"]
        Q -. New evidence .-> C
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
    alt Eligible and verified
        W->>D: Store canonical job and evidence
    else Uncertain or ineligible
        Note over W: Review or exclude from eligible feed
    end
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

---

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

---

## Engineering journey

Three product/data challenges and two programming challenges illustrate the design reflected in the implementation. The reasoning below is retrospective where development history is not documented.

| # | Challenge | Core Solution | Key Modules |
| --- | --- | --- | --- |
| **01** | Inconsistent & duplicate job listings | Shared DTO adapters + source-aware canonical identity | [Adapters](backend/app/ingestion/adapters.py) · [Identity](backend/app/ingestion/identity_v3.py) |
| **02** | Eligibility rules accepting/rejecting wrong jobs | Explicit versioned gates + separate freshness/publication check | [Eligibility v9](backend/app/ingestion/eligibility_v9.py) · [Publication](backend/app/ingestion/publication.py) |
| **03** | Resume tailoring must preserve truth | FactBook evidence + TruthGuard claim validation | [FactBook](backend/app/services/tailoring/factbook.py) · [TruthGuard](backend/app/services/tailoring/guard.py) |
| **04** | Database & file storage consistency | Uniquely keyed writes + Unit of Work + cleanup on failure | [Resume service](backend/app/services/resume.py) · [Unit of Work](backend/app/core/unit_of_work.py) |
| **05** | Out-of-order HTTP responses | `AbortController` cleanup + active-state guard + timeouts | [Jobs page](frontend/components/jobs/JobsPage.tsx) · [Cancellation tests](frontend/lib/jobs/request-cancellation.test.ts) |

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

---

## Why this tech stack?

I wanted a system that is easy to build, maintain and improve without adding unnecessary complexity.

| What I chose | Why I chose it | Why not the alternative? |
| --- | --- | --- |
| **Next.js + React + TypeScript** | The dashboard has many pages and reusable components. TypeScript helps catch data mistakes before running the app. | React + Vite is lighter, but I would need to set up routing separately. Next.js is more complex but provides more structure. |
| **Tailwind CSS** | Makes it easier to keep layouts, spacing and colors consistent. | CSS Modules offer cleaner, separate styles, but require more styling files. Tailwind can make component markup longer. |
| **Python + FastAPI** | Python is useful for processing job descriptions, applying rules and working with resume files. FastAPI makes it easy to expose that logic through validated APIs. | NestJS would let me use TypeScript everywhere, while Django offers more built-in features. Python fits the processing work better, although it means maintaining two languages. |
| **PostgreSQL** | Jobs, users, skills and applications are connected. PostgreSQL helps keep those relationships and records consistent. | MongoDB is flexible for changing document formats, but the relationships need more care. SQLite is easier to set up, but less suitable for concurrent writes. PostgreSQL requires more database maintenance. |
| **SQLAlchemy + Alembic** | Make database access reusable and allow the schema to change in a controlled way. | Raw SQL gives more direct control but requires more repetitive code. An ORM is convenient, though its queries still need checking. |
| **REST API + JSON** | The frontend can request jobs, profiles and applications through clear endpoints. Requests are easy to inspect and debug. | GraphQL allows more flexible data requests, but adds complexity that this dashboard does not currently need. REST may require several requests for some screens. |

### Why keep the architecture simple?

| Decision | Reason and trade-off |
| --- | --- |
| **Modular monolith instead of microservices** | One backend is easier to develop, test and deploy. Separate services may become useful if particular workloads need independent scaling. |
| **Rules instead of AI-only decisions** | Job eligibility should have clear, repeatable reasons. AI can help interpret difficult text later, but its output can vary and costs more to run. Rules still need regular updates. |
| **Managed hosting instead of self-hosting** | Less time maintaining servers, more time improving the product. The trade-off is provider limits and less infrastructure control. |

The alternatives are retrospective comparisons, not benchmark results. I would revisit these choices when the project's actual workload or requirements change.

[Detailed engineering notes](docs/engineering-notes.md)

---

## Reliability, testing & direction

| Area | Implemented design | Next improvement |
| --- | --- | --- |
| Data quality | Versioned rules, source evidence and publication checks | Reviewed precision/recall dataset and stronger source coverage |
| Reliability | Transactions, request cancellation, bounded timeouts | Failure recovery tests and storage reconciliation |
| Security | Authenticated API, CSRF checks, owner-scoped records and local database isolation | Continuous dependency and history scanning |
| Quality | Pytest, Vitest, Playwright and isolated PostgreSQL CI | Expand edge-case and browser coverage |

**Verified public snapshot:** 544 test cases passed, 41 migration revisions, clean build, and no known dependency vulnerabilities or secrets detected by the configured scans. See the [dated verification record](docs/public-verification.md) for scope and [current CI status](https://github.com/thanhtungnguyen-dev/studentsuccessful-public/actions/workflows/portfolio-checks.yml). No performance or hiring-outcome claims are made.

**Direction:** improve job coverage and decision accuracy first, then measure reliability and query performance before introducing more infrastructure.

---

## Run locally

Choose the [live product](https://studentsuccessful.vercel.app/) or the isolated browser-local demo. The latter requires **Git and Node.js 22.13–22.x only**, no account, database or API key.

```bash
git clone https://github.com/thanhtungnguyen-dev/studentsuccessful-public.git
cd studentsuccessful-public/frontend
npm ci
npm run dev
```

Open **[localhost:3000/demo](http://localhost:3000/demo)**, then explore [Jobs](http://localhost:3000/demo?tab=jobs), [Fit](http://localhost:3000/demo?tab=fit), [Resumes](http://localhost:3000/demo?tab=resumes) or [Tracker](http://localhost:3000/demo?tab=tracker).

| Want to… | Start here |
| --- | --- |
| Configure the demo, run checks or solve setup errors | [Developer guide](docs/developer-guide.md) |
| Inspect local API or disposable PostgreSQL setup | [Experimental backend setup](docs/developer-guide.md#3-work-on-the-backend) |
| See what has actually been verified | [Verification status](docs/public-verification.md) |

The CI runner installs, builds and exercises the fictional-data workspace. See the verification record for scope and remaining gaps. Never use production credentials.

---

## Explore the code

| Documentation | Implementation |
| --- | --- |
| [Engineering notes](docs/engineering-notes.md) | [Ingestion & rules](backend/app/ingestion) |
| [Architecture specification (historical)](docs/architecture.md) | [REST API](backend/app/api) · [Services](backend/app/services) |
| [Domain model](docs/domain-model.md) | [Database models](backend/app/models) · [Repositories](backend/app/repositories) |
| [Fit analysis](docs/fit-analysis.md) · [Analytics](docs/analytics.md) | [Frontend](frontend) |
| [Developer guide](docs/developer-guide.md) · [Public verification](docs/public-verification.md) | [Backend tests](backend/tests) |

This public source portfolio intentionally excludes private operational data and deployment workflows; live integration routes are unmounted. See the [public edition scope](docs/public-scope.md) for synchronization boundaries. No new open-source license is granted.

---

<div align="center">
  <strong>Better data. Explainable decisions. Students in control.</strong><br />
  <sub>Built by <strong>Thanh Tung Nguyen</strong> · <a href="SECURITY.md">Security</a> · <a href="THIRD_PARTY_NOTICES.md">Third-party notices</a> · <a href="docs/public-scope.md">Public edition scope</a></sub>
</div>
