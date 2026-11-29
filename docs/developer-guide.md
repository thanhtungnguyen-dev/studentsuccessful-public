# Developer guide

[Project overview](../README.md) · [Engineering notes](engineering-notes.md) · [Verification status](public-verification.md)

The public edition is a source portfolio. Its default frontend runs with fictional browser-local data; the optional API is a restricted development snapshot. Neither mode should connect to the live product's database or accounts.

## 1. Choose a development path

| Path | Requirements | Scope |
| --- | --- | --- |
| Browser demo (recommended) | Git, Node.js 22.13–22.x, npm | Explore UI, filters, fit analysis and tracking with sample data. No backend or credentials. |
| Backend source and checks | Python 3.13 (matches the original backend container), pip | Read source and run selected tests. |
| Optional local API (experimental) | Above plus disposable PostgreSQL | Explore API and migrations; full integration remains unverified. |

## 2. Start the demo

```bash
git clone https://github.com/thanhtungnguyen-dev/studentsuccessful-public.git
cd studentsuccessful-public/frontend
node --version
npm --version
npm ci
npm run dev
```

Visit [localhost:3000/demo](http://localhost:3000/demo). The default is demo mode. If an existing environment overrides that default, copy the provided example to `.env.local` from the frontend folder (do not overwrite an existing configuration without reviewing it).

macOS/Linux:

```bash
cp .env.local.example .env.local
```

Windows PowerShell:

```powershell
Copy-Item .env.local.example .env.local
```

The only required demo flag is `NEXT_PUBLIC_DEMO_MODE=true`; restart the development server after changing it.

### Explore a complete workflow

| Local entry point | What to try |
| --- | --- |
| [Job discovery](http://localhost:3000/demo?tab=jobs) | Search and filter fictional job records; open a job. |
| [Fit analysis](http://localhost:3000/demo?tab=fit) | Inspect recorded evidence and missing/unknown requirements. |
| [Resumes](http://localhost:3000/demo?tab=resumes) | Explore resume versions using sample data. |
| [Application tracker](http://localhost:3000/demo?tab=tracker) | Explore status changes and notes. |
| [Candidate profile](http://localhost:3000/demo?tab=profile) | Inspect the evidence used by the workspace. |

These deep links are defined by the [demo route](../frontend/app/demo/page.tsx). Use sample information only. Do not submit actual applications or enter real credentials as part of the demo.

### Frontend checks

From the frontend directory:

```bash
npm run type-check
npm run lint
npm test
npm run build
```

These commands are defined in [package.json](../frontend/package.json). For browser smoke tests, build first, install Chromium with `npx playwright install chromium` (use `--with-deps` on Linux if needed), then run `npm run test:e2e`. The config starts the built local demo; do not run another server on port 3000.

## 3. Work on the backend

Return to the repository root. Create an isolated Python environment.

macOS/Linux:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
```

Windows PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
```

Run the source checker, then a focused set of local regression suites:

```bash
python scripts/check_portfolio_source.py
python -m pytest -q -m "not integration"
```

The checker detects syntax errors, missing absolute internal module paths and migration graph problems. It is not a substitute for importing the application and running integration tests.

### Optional local API — experimental, not needed for the demo

Use a disposable PostgreSQL database named `studentsuccessful_demo` (or a name with the `studentsuccessful_demo_` prefix). Create a local database role with permissions limited to that database. Set the following in a new root `.env` file using your own local-only credentials; the example values are placeholders:

```dotenv
APP_ENV=development
DATABASE_URL=postgresql+psycopg2://demo_user:LOCAL_PASSWORD@127.0.0.1:5432/studentsuccessful_demo
FRONTEND_ORIGIN=http://localhost:3000
HOST=127.0.0.1
PORT=8000
STORAGE_BACKEND=local
```

Do not set a production migration URL. Review inherited environment variables first. The [database guard](../backend/app/core/portfolio_database.py) rejects non-loopback targets, other database names and URL query overrides.

From the repository root, with the virtual environment active:

```bash
python -m alembic -c backend/alembic.ini heads
python -m alembic -c backend/alembic.ini upgrade head
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Only run the migration against the disposable local database. Inspect [liveness](http://127.0.0.1:8000/health/live), [readiness](http://127.0.0.1:8000/health/ready) and [OpenAPI docs](http://127.0.0.1:8000/docs). Readiness may fail if dependencies are unavailable. The CI integration suite applies the migrations and exercises the API on disposable PostgreSQL 16; this particular interactive setup sequence is not independently verified on every OS.

To exercise local API-backed pages, explicitly set `NEXT_PUBLIC_DEMO_MODE=false` and `BACKEND_INTERNAL_URL=http://127.0.0.1:8000` in frontend/.env.local, then restart the frontend in a second terminal. Some live integration routes are deliberately absent; their public pages show an informational scope notice. The full frontend is not guaranteed to work in this optional mode.

### Run the opt-in database tests

Use a separate, disposable PostgreSQL 16 database named `studentsuccessful_demo_test_<suffix>`, never the ordinary demo database. Set `TEST_DATABASE_URL` to its local connection string and explicitly set `ALLOW_DISPOSABLE_TEST_DATABASE=1`. Then run:

```bash
python -m pytest -q --integration -m integration
```

The integration fixture applies migrations to that database and may commit or roll back synthetic records. Do not use a database containing real data. Without explicit opt-in, integration tests are skipped.

## 4. Find the code you need

```text
studentsuccessful-public/
├── frontend/
│   ├── app/             Routes and pages
│   ├── components/      UI and view state
│   └── lib/
│       ├── api/         Typed REST client
│       └── demo/        Fictional demo data and adapters
├── backend/
│   ├── app/
│   │   ├── api/         HTTP endpoints
│   │   ├── services/    Use cases and orchestration
│   │   ├── ingestion/   Source adapters and eligibility rules
│   │   ├── repositories/ Database queries
│   │   └── models/      Persistent entities
│   ├── alembic/         Schema revisions
│   └── tests/           Selected regression suites
├── scripts/             Source verification
└── docs/                Architecture, engineering decisions, verification
```

For a small change, trace a user action from its React component to the API client, route, service, repository and relevant test. If the change affects eligibility, add representative positive, negative and uncertain cases. If it changes persistence, inspect the migration and transaction boundaries.

## 5. Troubleshooting

| Symptom | What to check |
| --- | --- |
| Unsupported Node version | Use Node 22.13 or later within major version 22, as declared in package.json. |
| npm ci cannot download dependencies | Confirm registry/network access and keep the committed lockfile; do not regenerate it merely to bypass an error. |
| Demo route returns 404 | Ensure NEXT_PUBLIC_DEMO_MODE is true or unset; restart Next.js. |
| Port 3000 is occupied | Stop the other process before using the documented local origin. |
| Old fictional data remains | Use Reset sample records in the workspace information menu, or clear site data for localhost:3000 only. |
| Backend refuses database configuration | Use the dedicated local demo database; do not bypass the isolation guard. |
| Missing API route or failed import | Check the public snapshot scope and source checker; do not connect to production to work around it. |
| A check fails | Keep the exact error and reproduce in a clean environment before claiming a fix. |

## Verification boundary

The verified public CI run passed 304 offline backend tests, 11 disposable PostgreSQL tests, 226 Vitest tests and 3 Playwright browser tests. See the dated verification record for the tested revision and audit details.

The setup commands are aligned with the committed manifests, configuration and route definitions. CI verifies installation, build, offline and disposable database tests, and representative browser workflows. Check the current run before relying on these results for a new commit. The [verification record](public-verification.md) distinguishes reported checks from those that still need execution.

Screenshots in the README are archived browser captures from the original fictional-data demo, not proof of a fresh build or current production listings.
