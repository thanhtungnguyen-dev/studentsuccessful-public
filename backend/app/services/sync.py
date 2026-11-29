"""Bounded keyset deltas with a fixed high watermark; no descriptions or files."""
import base64
import json
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import and_, case, func, or_, select

from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.ingestion.publication import verification_window
from backend.app.models.application import Application
from backend.app.models.base import utc_now
from backend.app.models.job import NormalizedJob, published_eligible


def _cursor(value):
    return base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).decode()


def page(owner, uow, *, resource, cursor=None, since=None, limit=50):
    if resource not in {"jobs", "applications"} or not 1 <= limit <= 100:
        raise ValueError("Invalid sync resource/limit")
    now = utc_now()
    lower = since or datetime(1970, 1, 1, tzinfo=timezone.utc)
    upper, last_time, last_id = now, None, None
    if lower.tzinfo is None or lower > now:
        raise StudentSuccessfulException(422, "SYNC_CURSOR_INVALID", "Sync requires a past timezone-aware watermark")
    if cursor:
        try:
            if len(cursor) > 2048:
                raise ValueError()
            data = json.loads(base64.urlsafe_b64decode(cursor))
            if data["v"] != 1 or data["owner"] != str(owner) or data["resource"] != resource:
                raise ValueError()
            lower, upper, last_time = [datetime.fromisoformat(data[name]) for name in ("lower", "upper", "last_time")]
            last_id = UUID(data["last_id"])
            if any(value.tzinfo is None for value in (lower, upper, last_time)) or not lower <= last_time <= upper <= now:
                raise ValueError()
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise StudentSuccessfulException(422, "SYNC_CURSOR_INVALID", "Sync cursor is invalid for this account/resource") from exc
    if resource == "jobs":
        # Expiry is a real publication change even when no worker wrote a row.
        # Keep the synthetic event at its deterministic boundary, and use the
        # cursor's fixed upper watermark for visibility on every page.
        expiry = NormalizedJob.scope_verified_at + verification_window()
        deadline = NormalizedJob.scope_application_deadline_at
        boundary = func.least(expiry, deadline)
        changed = case((boundary <= upper, func.greatest(NormalizedJob.canonical_updated_at, boundary)),
                       else_=NormalizedJob.canonical_updated_at)
        fields = (NormalizedJob.id, NormalizedJob.title, NormalizedJob.application_url,
                  published_eligible(at=upper).label("visible"), NormalizedJob.lifecycle, changed.label("changed_at"))
        identity = NormalizedJob.id
        query = select(*fields)
    else:
        fields = (Application.id, Application.job_id, Application.job_title_snapshot, Application.company_name_snapshot,
                  Application.current_status, Application.version, Application.updated_at.label("changed_at"))
        changed, identity = Application.updated_at, Application.id
        query = select(*fields).where(Application.user_id == owner)
    query = query.where(changed >= lower, changed <= upper)
    if last_time is not None:
        query = query.where(or_(changed > last_time, and_(changed == last_time, identity > last_id)))
    rows = uow.session.execute(query.order_by(changed, identity).limit(limit + 1)).mappings().all()
    more, values = len(rows) > limit, [dict(row) for row in rows[:limit]]
    next_cursor = None
    if more:
        last = values[-1]
        next_cursor = _cursor(dict(v=1, owner=str(owner), resource=resource, lower=lower.isoformat(), upper=upper.isoformat(),
                                  last_time=last["changed_at"].isoformat(), last_id=str(last["id"])))
    for value in values:
        if resource == "jobs":
            if not value["visible"]:
                value.pop("title", None)
                value.pop("application_url", None)
    # Inclusive lower watermark intentionally overlaps boundary changes. Stable
    # entity ids/versions make replays harmless; no timestamp-only lost rows.
    return dict(contract_version=1, items=values, next_cursor=next_cursor, watermark=upper,
                supports_deletion_tombstones=resource == "jobs")
