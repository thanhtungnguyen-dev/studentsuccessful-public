# Analytics (AI auto-apply upgrade — Slice D)

> Historical design specification from the original project. Describes the full product architecture, not the currently runnable scope of this public snapshot.

`/analytics` shows how far your tracked applications get and where they stop. The Automation
page (Slice B/C) is the control side; this page is read-only.

## What is counted

- **Cohort:** applications in your tracker applied within the chosen period. A tracker row exists
  only because you recorded it or the worker saw a confirmation, so unverified and prepare-only
  automation never counts as applied.
- **Stages are "ever reached"**, from the append-only stage history
  (`application_stage_events`). A rejection after the second round leaves the second round
  counted. An application counts once per stage.
- **Invited vs completed** are separate: an interview invitation is not a completed interview.
- **Conversion denominators:** first → second round uses applications that reached the first
  round; second round → offer uses those that reached the second round. Offers with no recorded
  round are shown as direct offers; rounds are never invented.
- **Rejections:** each rejected application is in exactly one category — the last stage reached
  (`PRE_SCREEN`, `AFTER_OA`, `AFTER_SCREEN`, `AFTER_R1`, `AFTER_R2`, `AFTER_R3_PLUS`) or `UNKNOWN`
  when it was marked Interview by hand with no round recorded.
- **No response** is a label for an application still at Applied with no contact for 30/45/60
  days (your choice). It is not a rejection and does not change the tracker.
- **Group comparisons** (first recorded source, role, how you applied, resume used) are descriptive only;
  groups under 20 applications are flagged as small samples.

Marking Offer, Rejected or Withdrawn by hand in Applications now also adds a stage-history entry
(with the stage reached so far), so manual tracking feeds these numbers. Marking Interview by
hand records no round, because the round isn't known.

## Page

KPI tiles, "how far applications got" (bar chart + conversion table), "where rejections
happened", "by the week you applied", and a group comparison table. Every bar, tile and row opens
the list of real applications behind it, each linking to `/applications?q=<company>`. Each chart
also has a button list with the same values for keyboard and screen-reader use. The period,
no-response window and grouping are kept in the URL.

Charts use **Recharts 3.10.1** (MIT) with the app's colour tokens.

## API (read-only, owner-scoped, `no-store`)

All accept `start`, `end` (applied dates in the account's configured timezone, inclusive) and `no_response_days` (30, 45, 60).

| | |
|---|---|
| `GET /api/v1/analytics/dashboard` | One cohort load returning all charts, drill-down applications and timezone (used by the page) |
| `GET /api/v1/analytics/overview` | KPIs, conversions with numerator/denominator, rejection categories |
| `GET /api/v1/analytics/funnel` | Applications that ever reached each stage |
| `GET /api/v1/analytics/timeseries` | Per week applied (Monday, account timezone), including empty weeks |
| `GET /api/v1/analytics/breakdown?dimension=source\|role\|portal\|resume` | Group comparison |
| `GET /api/v1/analytics/applications` | The cohort rows behind every segment |

Segments carry `application_ids`, so a chart can always be traced to its applications.
Setting: `FEATURE_ANALYTICS`. V3 groups submitted resumes by their full immutable file hash
with a short display label. Different files sharing a title or hash prefix remain separate.
The page cancels obsolete reads when filters change.

## Limits

- History begins when stage events began; older applications marked Interview by hand appear as
  "round not recorded".
- No location breakdown and no CSV export yet.
- Weeks and period boundaries use the account timezone (default America/Edmonton).
- Rhed-Dev/job-application-tracker (MIT) was a design reference for history-based funnels; no
  code was copied.
