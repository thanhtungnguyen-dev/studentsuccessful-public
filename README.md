<div align="center">
  <img src="frontend/public/brand/studentsuccessful-horizontal-transparent.png" alt="StudentSuccessful" width="340" />

  <h1>StudentSuccessful</h1>

  <p><strong>From scattered internship listings to a focused, evidence-driven career workspace.</strong></p>

  <p>Discover opportunities · Verify eligibility · Understand your fit · Prepare · Track</p>

  <a href="https://studentsuccessful.vercel.app/"><strong>Explore the live product</strong></a>
  &nbsp;·&nbsp;
  <a href="#system-design">System design</a>
  &nbsp;·&nbsp;
  <a href="#engineering-journey">Engineering journey</a>
  &nbsp;·&nbsp;
  <a href="#why-this-tech-stack">Tech stack decisions</a>
  &nbsp;·&nbsp;
  <a href="#run-locally">Local setup</a>

  <br /><br />

  <img alt="Next.js" src="https://img.shields.io/badge/Next.js-Frontend-171717?style=flat-square" />
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-Typed%20client-3178C6?style=flat-square" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-REST%20API-008D83?style=flat-square" />
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-Database-4169E1?style=flat-square" />
</div>

---

## Why I built StudentSuccessful

Finding an internship is not simply a search problem. A student may need to check dozens of career pages, distinguish a real undergraduate opportunity from an unrelated role, remember application deadlines, and repeatedly compare job descriptions against their own experience.

I wanted to reduce that repetitive work without replacing the student's judgment. The goal is a single workspace that answers three practical questions:

| Question | What StudentSuccessful provides |
| --- | --- |
| **What can I apply to?** | A structured feed of relevant early-career opportunities, with eligibility and source verification. |
| **Am I a good fit?** | An explanation of recorded matching skills, missing evidence and requirements that remain unknown. |
| **What should I do next?** | Resume preparation, review steps and application tracking. |

The interesting engineering problem is not building another job board. It is making information from unreliable, constantly changing sources useful enough to act on.

## System design

The system uses a **modular monolith**: a Next.js frontend, one modular FastAPI application and a PostgreSQL database. Background discovery and preparation are separate from interactive requests. This keeps deployment and debugging manageable while preserving clear boundaries for future growth.

### 1 · The big picture

```mermaid
flowchart TB
    subgraph INPUT["01 · Discover"]
        direction LR
        A["Official career pages / ATS"]
        B["External discovery agents"]
    end
    subgraph DATA["02 · Make data trustworthy"]
        direction LR
        C["Source adapters<br/>Normalize"]
        D["Canonical identity<br/>Deduplicate"]
        E["Rule engine<br/>Eligibility + freshness"]
        C --> D --> E
    end
    A --> C
    B --> C
    E -->|"Verified and eligible"| DB[("PostgreSQL<br/>Canonical jobs + user data")]
    E -->|"Uncertain"| Q["Needs verification"]
    Q -. "New evidence / review" .-> E
    subgraph APP["03 · Serve the student"]
        direction LR
        UI["Next.js<br/>Student dashboard"] <-->|"HTTPS / JSON"| API["FastAPI<br/>REST endpoints"]
        API <--> S["Services<br/>Business logic"]
        S <--> R["Repositories<br/>SQLAlchemy"]
    end
    R <--> DB
    S --> F["Fit analysis<br/>Resume preparation"]
    F --> H["Student review<br/>Application tracking"]

    classDef input fill:#E0F2FE,stroke:#0284C7,color:#0C4A6E,stroke-width:1px
    classDef process fill:#EEF2FF,stroke:#6366F1,color:#312E81,stroke-width:1px
    classDef storage fill:#DCFCE7,stroke:#16A34A,color:#14532D,stroke-width:2px
    classDef review fill:#FEF3C7,stroke:#D97706,color:#78350F,stroke-width:1px
    class A,B input
    class C,D,E,UI,API,S,R,F process
    class DB storage
    class Q,H review
```

The discovery path prepares the shared job data before students browse it. The interactive path reads that data, combines it with the signed-in student's own records when necessary, and returns a predictable response. Searching the dashboard does not need to trigger a new crawl of employer websites.

### 2 · What each layer does

| Layer | Responsibility | Why it exists |
| --- | --- | --- |
| **Frontend** — Next.js, React, TypeScript | Pages, filters, forms and presentation | Keep UI separate from business decisions. |
| **REST API** — FastAPI, Pydantic | Validate input, authenticate users, return JSON | Define a predictable boundary between client and server. |
| **Services & rules** — Python | Eligibility, fit analysis, preparation and workflow decisions | Make business behavior reusable and independently testable. |
| **Repositories** — SQLAlchemy | Query and update persistent data | Keep database access out of UI and route handlers. |
| **Storage** — PostgreSQL, Alembic | Jobs, evidence, profiles, application state and schema evolution | Preserve consistency and relationships over time. |

The code is organized around these responsibilities rather than treating every feature as a separate microservice.

### 3 · One complete cycle: from discovery to the dashboard

Imagine an illustrative posting: **Software Engineering Intern — Toronto — Summer 2027**.

```mermaid
sequenceDiagram
    participant Source as Employer / ATS
    participant Worker as Discovery pipeline
    participant Rules as Rule engine
    participant DB as PostgreSQL
    participant UI as Student browser
    participant API as Next.js / FastAPI

    Worker->>Source: HTTPS GET public posting
    Source-->>Worker: JSON or HTML
    Worker->>Worker: Normalize fields and resolve duplicates
    Worker->>Rules: Evaluate location, term, role and evidence
    alt Verified and eligible
        Rules-->>Worker: Accept for publication
        Worker->>DB: Insert or update canonical job
    else Unclear or not eligible
        Rules-->>Worker: Hold for verification or exclude
    end
    UI->>API: GET /api/v1/jobs?keyword=software
    API->>API: Authenticate and validate query
    API->>DB: Filter and paginate through service / repository
    DB-->>API: Matching job rows
    API-->>UI: 200 OK + JSON
    UI->>UI: Render job cards
    UI->>API: GET /api/v1/jobs/{id}/fit
    API->>DB: Read job requirements and owned skill evidence
    DB-->>API: Requirements and candidate facts
    API-->>UI: Matched / missing / unknown
    UI->>UI: Student reviews and decides next action
```

There are two distinct kinds of HTTPS request here: the discovery worker requests public employer data, and the browser requests already-processed data from StudentSuccessful.

For example, a signed-in user searching for software opportunities sends:

```http
GET /api/v1/jobs?keyword=software&page=1&page_size=10
```

FastAPI validates the filters and session, the job service builds search criteria, and the repository queries PostgreSQL. The browser receives a JSON response and displays the matching page. When the student opens Fit Analysis, a separate request reads the job requirements and the student's own recorded evidence.

This is deliberately not a system that estimates a student's probability of being hired. A missing recorded skill means there is no matching evidence in the current records, not that the student lacks the ability.

## Engineering journey

Three product/data challenges and two implementation-level challenges illustrate the engineering decisions reflected in the code. The reasoning is a retrospective explanation of the design, not a claim that every alternative was attempted in this order.

### Challenge 01 — Different websites describe the same job differently

**Problem.** Employers use different ATS platforms, field names, URLs and date formats. The same vacancy may appear on several websites. Treating each scraped row as a new job would produce duplicates and inconsistent results.

**Initial reasoning.** Instead of making the dashboard understand every source, establish one internal job representation first. Separate the source-specific code from the rest of the application.

**Refining the idea.** A common schema alone is not enough: titles and URLs can change, and two similar titles can represent different jobs. Canonical identity, source observations and explicit validation make the normalization process more reliable.

**Solution.** Source adapters convert external records into a shared DTO; normalization and identity rules feed a canonical job record. Repeated observations can update an existing record rather than blindly inserting another.

**Remaining challenge.** Ambiguous identities and new ATS formats still need better fixtures, review and source coverage. Deduplication is an ongoing data-quality problem, not a permanently solved one.

Code: [ingestion adapters](backend/app/ingestion/adapters.py) · [identity rules](backend/app/ingestion/identity_v3.py) · [canonical job service](backend/app/services/canonical_jobs.py)

### Challenge 02 — Keyword matching is not enough to establish eligibility

**Problem.** A title containing “intern” or “AI” does not prove that a job is an undergraduate technical opportunity in Canada. Strict rules can also accidentally remove relevant interdisciplinary positions.

**Initial reasoning.** Turn eligibility into smaller questions: Is the role technical? Is it in Canada? Does the posting support the target term and career stage? Is there evidence it is open?

**Refining the idea.** Separate content eligibility from the freshness of official evidence. Distinguish explicit exclusion from missing information. When the technical-role gate proved too narrow, version 9 widened recognition of technical work while preserving the other eligibility gates.

**Solution.** A versioned rule-based engine evaluates the posting and provides an explainable outcome. Uncertain candidates require verification; the main feed is guarded by publication rules. An unavailable source does not, by itself, prove a job has closed.

```mermaid
flowchart TD
    A["Normalized job"] --> B{"Eligibility rules<br/>Role · Country · Term · Career stage"}
    B -->|"Explicitly ineligible"| X["Exclude"]
    B -->|"Insufficient evidence"| Q["Needs verification"]
    B -->|"Eligible"| C{"Official evidence<br/>fresh and open?"}
    C -->|"Yes"| P["Publish to job feed"]
    C -->|"No / uncertain"| Q
    Q -. "Review or new official observation" .-> B
    classDef good fill:#DCFCE7,stroke:#16A34A,color:#14532D
    classDef wait fill:#FEF3C7,stroke:#D97706,color:#78350F
    classDef bad fill:#FEE2E2,stroke:#DC2626,color:#7F1D1D
    classDef step fill:#EEF2FF,stroke:#6366F1,color:#312E81
    class P good
    class Q wait
    class X bad
    class A,B,C step
```

**Remaining challenge.** No deterministic policy understands every job description. The direction is to measure false positives and false negatives on reviewed examples, extend evidence extraction and improve the rules without weakening the publication gate.

Code: [eligibility v9](backend/app/ingestion/eligibility_v9.py) · [scope policy](backend/app/ingestion/job_scope.py) · [publication rules](backend/app/ingestion/publication.py)

### Challenge 03 — Resume personalization must not invent experience

**Problem.** A job description might request a technology that the student has never used. Optimizing a resume only for keyword overlap can misrepresent qualifications.

**Initial reasoning.** Use the student's confirmed facts as the source of truth, not the job description.

**Refining the idea.** Separate candidate evidence from document generation. A tailoring provider should propose wording; an independent guard should evaluate what it proposes.

**Solution.** Fit analysis reconciles exact canonical skill identifiers. Resume preparation builds from a FactBook, checks proposed bullets against their supporting facts, and retains reviewable decisions. Unsupported numbers, technologies and other factual claims can cause a bullet to be rejected or replaced with source wording.

**Remaining challenge.** Exact skill matching can miss related concepts, and rule-based truth checks cannot prove all semantic claims. The direction is better evidence retrieval and measured improvements to semantic matching, while keeping human review and factual grounding.

Code: [fit service](backend/app/services/fit.py) · [FactBook](backend/app/services/tailoring/factbook.py) · [truth guard](backend/app/services/tailoring/guard.py)

### Challenge 04 — Keeping database records and uploaded files consistent

**Problem.** Uploading a resume involves two different systems: file storage and PostgreSQL. A file may be written successfully, but the database insert may fail. Deleting the file first has the opposite risk: a database record could still reference a file that no longer exists.

**Initial reasoning.** Keep each database operation inside a transaction. However, rolling back PostgreSQL cannot automatically undo a filesystem or object-storage operation.

**Refining the idea.** Treat file storage and database writes as separate failure boundaries. Decide which intermediate failure is safer, and use compensating cleanup instead of assuming both systems share one atomic transaction.

**Solution.** The resume service validates the file, locks the owned resume record, generates a unique storage key, saves the file and commits the version metadata through a Unit of Work. If the upload or database operation raises an error, it attempts to remove the newly written file. For deletion, it commits metadata removal first and then attempts file cleanup.

```mermaid
flowchart LR
    A["Validate upload"] --> B["Save file"]
    B --> C["Insert metadata"]
    C --> D{"Commit succeeds?"}
    D -->|"Yes"| E["Return resume version"]
    D -->|"Failure"| F["Attempt file cleanup<br/>Rollback uncommitted DB changes"]
    B -->|"Failure"| F
    classDef step fill:#EEF2FF,stroke:#6366F1,color:#312E81
    classDef good fill:#DCFCE7,stroke:#16A34A,color:#14532D
    classDef fail fill:#FEF3C7,stroke:#D97706,color:#78350F
    class A,B,C,D step
    class E good
    class F fail
```

**Remaining challenge.** Compensation is best-effort, not a distributed transaction. A process crash, an uncertain database commit outcome or a failed cleanup can still create inconsistent state or orphaned files. The next step is to test these failure cases and add reconciliation with safe, retryable cleanup.

Code: [resume service](backend/app/services/resume.py) · [Unit of Work](backend/app/core/unit_of_work.py) · [storage abstraction](backend/app/core/storage.py)

### Challenge 05 — Preventing stale results when HTTP requests finish out of order

**Problem.** A student searches for software jobs and immediately switches to data jobs. Request A starts first, but request B may finish first. If A returns later and overwrites the UI, the displayed jobs no longer match the active filters. Slow or failed requests can also leave the interface in an incorrect loading state.

**Initial reasoning.** Fetch results whenever the filters change. But the order in which asynchronous requests complete is not guaranteed to match the order in which they were started.

**Refining the idea.** Tie the lifetime of a request to the view that initiated it. Distinguish an intentionally cancelled request from a genuine network failure, and bound how long the client waits.

**Solution.** The jobs page uses an AbortController, cancels obsolete requests during effect cleanup and guards against stale updates. The typed API client combines cancellation with a request timeout. The cancellation tests check that obsolete list/detail reads are not retried and that real network errors remain distinguishable.

```mermaid
sequenceDiagram
    participant U as Student
    participant UI as React view
    participant API as REST API
    U->>UI: Search software
    UI->>API: Request A
    U->>UI: Change filter to data
    UI->>UI: Cancel A / invalidate old view
    UI->>API: Request B
    API-->>UI: B returns matching jobs
    UI-->>U: Display data jobs
    Note over UI,API: An obsolete response cannot replace the current view
```

**Remaining challenge.** Browser cancellation does not guarantee that work already started on the server stops. The next step is to measure rapid-filter workloads, test delayed and out-of-order responses end to end, and refine debouncing, request deduplication and query efficiency where measurements justify them.

Code: [JobsPage](frontend/components/jobs/JobsPage.tsx) · [API client](frontend/lib/api/client.ts) · [shared request helper](frontend/lib/api/request.ts) · [cancellation tests](frontend/lib/jobs/request-cancellation.test.ts)

## Why this tech stack?

The project needs an interactive dashboard, predictable data validation, a rule engine that can evolve, and relational data that stays consistent. The stack is chosen around those needs rather than around the number of technologies used.

The comparisons below explain the rationale for the implemented stack and evaluate reasonable alternatives in hindsight. They are not a claim that every alternative was prototyped or benchmarked.

| Layer | Selected technology | Why it fits this project |
| --- | --- | --- |
| Frontend | Next.js + React + TypeScript | A routed dashboard, reusable components and typed API contracts. |
| Styling | Tailwind CSS | Consistent responsive layouts without maintaining a separate styling system. |
| Backend | Python + FastAPI + Pydantic | Rule-heavy business logic, validated data and generated OpenAPI contracts. |
| Data | PostgreSQL + SQLAlchemy + Alembic | Relational constraints, transactions, flexible queries and versioned schema changes. |
| Communication | REST + JSON over HTTPS | Clear resource boundaries and straightforward debugging. |
| Verification | Pytest + Vitest; Playwright tooling | Test pure rules, API/client behavior and eventually full browser workflows. |

### Frontend — Next.js, React and TypeScript

| Option | Strengths | Limitations for StudentSuccessful |
| --- | --- | --- |
| **Next.js + React + TypeScript (selected)** | File-based routing, reusable UI, integrated build and deployment, compile-time type checking. | Framework conventions, client/server boundaries and more build complexity than a small SPA. Types do not replace runtime validation. |
| React + Vite | Lightweight tooling, fast development and straightforward client-only rendering. | Routing, backend proxy configuration and deployment conventions need separate decisions; perfectly viable for an authenticated dashboard. |
| Vue / Nuxt | Accessible component model and integrated routing with Nuxt. | Another ecosystem and learning path; switching offers no demonstrated benefit for this existing React codebase. |
| Plain JavaScript | Minimal setup and quick prototypes. | Less compile-time protection as API payloads and UI state grow. |

**Decision:** Next.js provides a structured application shell, while React and TypeScript help keep a growing dashboard maintainable. The typed client can consume generated OpenAPI types instead of duplicating backend contracts by hand. Server rendering is not essential to every authenticated page; a Vite SPA would remain a reasonable alternative if framework overhead became a measurable problem.

Tailwind was selected for shared spacing, layout and responsive conventions. Its utility-heavy markup can be harder to read; CSS Modules would provide more isolated, semantic styles but require more separate styling definitions. Reusable components are the way to keep utility classes from spreading inconsistently.

### Backend — Python, FastAPI and Pydantic

| Option | Strengths | Limitations for StudentSuccessful |
| --- | --- | --- |
| **FastAPI + Python (selected)** | Pydantic request/response validation, OpenAPI generation and a natural fit for text processing, deterministic rules and future ML experiments. | Runtime Python execution, separate frontend/backend toolchains, and explicit choices for ORM, authentication and migrations. |
| Express / NestJS + TypeScript | A shared language across the stack; NestJS provides strong application structure. | Express needs additional validation and architecture choices. NestJS adds conventions and abstractions; a Python rule or ML subsystem might still be needed later. |
| Django + Django REST Framework | Mature ORM, authentication, admin tools and a broad ecosystem. | More built-in conventions than this API-focused, separately rendered application needs. A good option if admin and integrated CRUD become dominant requirements. |

**Decision:** Python supports the rule engine and document processing without introducing a second service just for those tasks. FastAPI exposes that logic through typed, validated endpoints. CPU-heavy parsing or model inference should still be kept out of latency-sensitive requests when necessary; an async framework alone does not make CPU-heavy work faster.

### Database — PostgreSQL, SQLAlchemy and Alembic

| Option | Strengths | Limitations for StudentSuccessful |
| --- | --- | --- |
| **PostgreSQL (selected)** | Foreign keys, constraints, transactions, indexes, joins and JSONB where flexible metadata is useful. | Managed connection limits, migration planning and query/index tuning as data grows. |
| MongoDB | Flexible document shapes and natural storage of heterogeneous raw records. | Cross-entity consistency and relational queries can require additional modeling and application logic; transactions exist but do not remove that design work. |
| SQLite | Very simple local setup; useful for small embedded applications and some tests. | Single-writer concurrency and different database semantics make it a less representative choice for this multi-user, worker-driven PostgreSQL application. |
| MySQL | Mature relational database, transactions and broad hosting support. | Also viable; PostgreSQL's combination of relational constraints, JSONB and query features fits the current data model. Switching has no demonstrated payoff. |

**Decision:** Jobs, source observations, skills, resume versions and applications have relationships that should remain consistent. PostgreSQL is the authoritative store for that reason. SQLAlchemy fits the Python backend and lets repositories share an explicit transaction; Alembic makes schema changes versioned and reviewable.

Raw SQL offers precise query control but can increase repeated mapping code. An ORM improves maintainability at the cost of abstraction overhead and possible inefficient queries; generated SQL and query plans still need inspection. Prisma is a strong alternative in a TypeScript backend, but adopting it here would introduce a different persistence toolchain without resolving a demonstrated problem.

### API and architecture — REST, modular monolith and background work

- **REST vs. GraphQL:** REST makes resource-oriented operations easy to inspect, validate and test. GraphQL offers flexible client-selected fields but introduces schema, resolver, authorization and query-complexity concerns. The current dashboard does not establish a need for that additional complexity.
- **Modular monolith vs. microservices:** A single modular backend is easier to develop and debug at the project's current scale. Microservices enable independent deployment and scaling, but introduce network failures, operational overhead and distributed data consistency problems. Clear service boundaries keep future extraction possible; the decision can be revisited when a workload justifies it.
- **Stored job feed vs. live scraping on each search:** Preprocessing in a background discovery path avoids making student requests wait for external career websites. The trade-off is freshness lag, which is managed through verification and source state rather than treating stored data as permanently current.
- **Deterministic rules vs. LLM-only decisions:** Rules offer repeatability and explicit reasons but need maintenance for unfamiliar wording. Models can help extract or interpret ambiguous text, but add cost, latency and nondeterminism. The direction is to use model assistance where it adds measurable value while retaining evidence-based publication and review.

### Deployment — keep operational complexity proportional to the project

The existing product uses Vercel for the frontend; the operational backend and managed PostgreSQL are maintained separately. Hosting choices favor managed services over running a full infrastructure platform for an early-stage product.

| Approach | Advantages | Trade-off |
| --- | --- | --- |
| **Vercel frontend + separately hosted API + managed PostgreSQL** | Straightforward frontend deployment, independent backend runtime and less database administration. | Provider quotas, connection limits, cold starts where applicable, and cross-service configuration must be managed. |
| One VM / self-hosted Docker stack | More control and potentially predictable infrastructure cost. | The developer owns patching, backups, process supervision and deployment reliability. |
| Kubernetes / multi-service cloud architecture | Fine-grained deployment and scaling control. | High operational burden before traffic and team size justify it. |

For the public portfolio, the existing live link is reused. There is no second production deployment or new infrastructure requirement.

## Design trade-offs

| Decision | Benefit | Trade-off |
| --- | --- | --- |
| Modular monolith before microservices | Easier development, debugging and deployment | Components may need separation as real load grows. |
| Rule-based decisions before AI-only classification | Explainable, reproducible eligibility outcomes | New wording and edge cases require policy updates. |
| Verify before publication | Higher confidence in the job feed | Some legitimate jobs may be delayed pending evidence. |
| Evidence-first resume preparation | Reduces unsupported claims | Less freedom in generated content. |
| Asynchronous discovery, stored job feed | Interactive requests are not blocked by crawling | The feed is only as fresh as the latest verification. |

## Current status & direction

The project is evolving toward a more reliable student career system, not a fully autonomous applicant. The core direction is **better data, explainable decisions and useful human review**.

- **Implemented in the source:** a versioned eligibility policy, normalized job models, typed REST contracts, candidate evidence, fit analysis, resume preparation and application tracking.
- **Continuing to improve:** source coverage, eligibility calibration, freshness, duplicate resolution, evaluation of resume quality and reliability under failure.
- **Next engineering priorities:** representative regression datasets, measurable precision and recall, out-of-order request tests, storage reconciliation, reproducible builds and security verification.

The existing Vercel product and private operational system are maintained separately. This public repository is a source portfolio with a local fictional demo, selected regression suites and an isolated backend. It does not include production secrets, private operational data or deployment workflows. Live integration routes are deliberately unmounted. Full independent build, migration, regression and security verification are still pending; see the [verification checklist](docs/public-verification.md) for the scope of previously recorded checks.

## Run locally

The quickest way to explore the project is the [existing Vercel product](https://studentsuccessful.vercel.app/). No separate public deployment is needed.

To explore the browser-local sample-data workspace from source, use Node.js 22 (at least 22.13):

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:3000/demo`. Use fictional information only. Demo mode defaults to local browser storage and does not require a production account or database. Installation and end-to-end execution from this public snapshot still need independent verification.

<details>
<summary><strong>Development checks</strong></summary>

From the frontend directory:

```bash
npm run type-check
npm run lint
npm test
npm run build
```

From the repository root, with an isolated Python environment:

```bash
python -m pip install -r backend/requirements.txt
python scripts/check_portfolio_source.py
python -m pytest backend/tests/test_portfolio_database_isolation.py backend/tests/test_resume_parser.py backend/tests/test_phase4_eligibility_v6.py backend/tests/test_phase4_eligibility_v6_scope.py backend/tests/test_phase4_positive_undergraduate.py backend/tests/test_description_condense.py
```

The optional public API backend restricts database targets to loopback and dedicated demo database names. Alembic applies the same restrictions. Do not connect this repository to production infrastructure.

</details>

## Explore the engineering

| Documentation | Source |
| --- | --- |
| [Architecture specification](docs/architecture.md) | [Backend API](backend/app/api) |
| [Domain model](docs/domain-model.md) | [Database models](backend/app/models) |
| [Fit analysis](docs/fit-analysis.md) | [Business services](backend/app/services) |
| [Analytics](docs/analytics.md) | [Frontend](frontend) |
| [Verification checklist](docs/public-verification.md) | [Regression tests](backend/tests) |

The historical architecture documents describe earlier design phases; the README explains the current high-level design. The public snapshot intentionally excludes certain live integrations.

## Security & licensing

Report suspected exposure privately to the repository owner. See [SECURITY.md](SECURITY.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). This snapshot does not grant a new open-source license; third-party material retains its original terms.

<div align="center">
  <strong>Built to make the internship search more organized, reliable and explainable.</strong>
</div>
