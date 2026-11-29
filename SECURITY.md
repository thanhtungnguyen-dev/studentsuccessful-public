# Security policy

This repository is a disconnected portfolio source edition. It must not contain real resumes, job application records, private account identifiers, tokens, database credentials or live infrastructure configuration.

If you notice a suspected secret or personal information, contact the repository owner privately. Do not include sensitive details in a public issue or pull request. Credentials exposed in Git history should be treated as compromised and rotated by their owner.

Release gates: full repository and Git-history secret scan, dependency audit, review of binary assets and third-party notices, fresh frontend build/type-check/tests, backend migration and regression tests in an isolated database, and review of outbound network and integration behavior. Until these gates pass, this snapshot is not production-ready and should not be represented as fully security-audited.
