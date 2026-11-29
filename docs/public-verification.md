# Public portfolio verification

The public source repository is separate from the existing Vercel product. It must never deploy to that product, use its secrets, connect to its production database, or launch its live workers.

## Verification gates

| Gate | How to verify |
| --- | --- |
| Python syntax, internal import paths and Alembic revision graph | `python scripts/check_portfolio_source.py` |
| Isolated database target guard | `python -m pytest backend/tests/test_portfolio_database_isolation.py` |
| Rule-based job eligibility and text condensation | Run the focused backend suites in [developer guide](developer-guide.md) |
| Frontend types, tests and build | `npm ci`, `npm run type-check`, `npm test`, `npm run build` from frontend |
| Local API and migrations | Use a disposable PostgreSQL database named studentsuccessful_demo or studentsuccessful_demo_test; no production credentials |
| Release security | Full history secret scan, dependency vulnerability audit, and manual review of data/assets |

The source checker is structural only. It cannot detect all import-time errors, package incompatibilities, dynamic imports, schema changes or credential leaks. It deliberately reports unresolved modules rather than treating them as a successful check.

## Confirmed evidence

On November 29, 2026, the database guard and its test file were copied into an isolated temporary directory and their Git blob hashes matched the published files. All nine test cases passed with SQLAlchemy 2.0.50. This establishes only the guard behavior for those cases. It is not a full repository test, dependency audit, migration run or production test.

The current eligibility v9 regression suite is included with an independent synthetic fixture; its execution has not yet been verified. The remaining gates are not yet verified. Never claim the original project's test totals as results for the public snapshot.
