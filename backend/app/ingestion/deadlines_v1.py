"""Conservative parsing of explicit official deadlines; raw metadata stays intact."""

import re
from datetime import datetime, timedelta, timezone


def deadline_upper_bound(value):
    if not isinstance(value, str):
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            # Unknown timezone: only quarantine once even UTC-12 has elapsed.
            return datetime.fromisoformat(value).replace(tzinfo=timezone.utc) + timedelta(days=1, hours=12)
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result.astimezone(timezone.utc) if result.tzinfo is not None else None
    except ValueError:
        return None


def official_deadline(record):
    metadata = getattr(record, "metadata", None)
    value = metadata.get("deadline") if isinstance(metadata, dict) else getattr(metadata, "deadline", None)
    return deadline_upper_bound(value)
