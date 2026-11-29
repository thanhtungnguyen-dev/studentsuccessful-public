"""Evidence-grounded, job-specific resume generation (Slice A).

The package is split into pure, database-free modules so the truthfulness and
round-trip guarantees can be tested without a model, network, or database:

* ``factbook``   — the candidate-owned facts a tailored resume may present.
* ``documents``  — the structured resume document rendered to PDF/DOCX.
* ``providers``  — optional model adapters that *propose* a selection/rewording.
* ``guard``      — rejects any proposal text that is not supported by cited facts.
* ``render_pdf`` / ``render_docx`` — deterministic, dependency-free renderers.
* ``ats_check``  — local proxy parseability and requirement-coverage checks that
  re-parse the exported files with StudentSuccessful's real resume parser.
* ``engine``     — the bounded (max three revisions) improvement loop.

Local proxy scores are never an employer ATS result.
"""
