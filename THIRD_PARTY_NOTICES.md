# Third-party notices (backend)

UI notices for the frontend are in `frontend/THIRD_PARTY_NOTICES.md`.

## Resume-Matcher — Apache License 2.0

- Project: https://github.com/srbhr/Resume-Matcher
- Reviewed commit: `5dd37feefce4a4d74441a6f5ca4ecac3499d1a1a` (November 13, 2026)
- Copyright: srbhr and Resume-Matcher contributors
- License: Apache License 2.0 — full text in `licenses/Resume-Matcher-Apache-2.0.txt`.
  The repository has no `NOTICE` file at that commit.

Adapted (modified) portions, each marked in the file header:

| StudentSuccessful file | Upstream source | What was adapted | Changes |
|---|---|---|---|
| `backend/app/services/tailoring/ats_check.py` | `apps/backend/app/services/ats_parse/normalize.py`, `roundtrip.py`, `checks.py` | NFKC/casefold token normalization, Kendall-tau order fidelity, the parse-check report shape (id / category / severity / status) and check ideas (text layer, garbled glyphs, contact fields, headings, page count) | Rewritten to run on StudentSuccessful's own `ResumeParser` output; line-level recall instead of the upstream field model; pdfminer/python-docx and layout-box checks not ported; English parser vocabulary only |
| `backend/app/services/tailoring/guard.py` | `apps/backend/app/services/resume_preservation.py` | The number/metric regular expression | Used to reject unsupported numbers in model rewrites; the rest of the guard is original |

No Resume-Matcher database, API, prompt, frontend or PDF (headless Chromium) code is used.

## Adobe Core 14 font metrics (via pypdf)

`backend/app/services/tailoring/render_pdf.py` reads Helvetica glyph widths at runtime from
`pypdf._codecs.core_font_metrics` (pypdf is an existing pinned dependency, BSD-3-Clause). Those
metrics are generated from Adobe's Core 14 AFM files, which pypdf distributes with Adobe's notice.
No metrics are copied into this repository.

## Playwright (optional local worker)

`backend/requirements.worker.txt` installs Microsoft Playwright for Python (Apache-2.0) for the
local application worker only; it is not part of the API image. No Playwright source is copied.

## Recharts (frontend)

`recharts` 3.10.1 (MIT) draws the Analytics charts. Installed from npm; no source copied.
