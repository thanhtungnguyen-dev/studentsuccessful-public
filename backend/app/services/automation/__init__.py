"""Application automation policy (Slice B).

Pure, database-free modules decide *what may happen*; the local browser worker
(``backend/apply_worker``) only carries those decisions out:

* ``portals``      — URL canonicalization, portal detection, allowlist/prohibited sites.
* ``questions``    — question fingerprints, field kinds and risk levels.
* ``answers``      — resolve each detected field from profile facts, the approved
  answer bank, or this application's user-provided answers; never infer
  sensitive facts.
* ``state``        — automation statuses, legal transitions, pause/submit gates.
* ``confirmation`` — decide whether a page proves a submission.

Nothing here bypasses CAPTCHA/OTP or bot defenses, and nothing marks an
application submitted without observed confirmation evidence.
"""
