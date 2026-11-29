"""Timezone-aware schedule calculations only; account activation is separate."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def next_occurrence(after: datetime, timezone_name: str, times: list[str]) -> datetime | None:
    if after.tzinfo is None:
        raise ValueError("Schedule timestamps require a timezone")
    if not times:
        return None
    valid = set()
    for value in times:
        parsed = datetime.strptime(value, "%H:%M")
        if parsed.strftime("%H:%M") != value:
            raise ValueError("Use HH:MM")
        valid.add(value)
    zone = ZoneInfo(timezone_name)
    moment = after.astimezone(timezone.utc).replace(second=0, microsecond=0) + timedelta(minutes=1)
    # Iterate real instants: missing local times are skipped, repeated times run
    # only at fold=0. No naive replace(tzinfo=...) ambiguity and no sleep loop.
    for _ in range(8 * 24 * 60):
        local = moment.astimezone(zone)
        if local.fold == 0 and local.strftime("%H:%M") in valid:
            return moment
        moment += timedelta(minutes=1)
    return None


def occurrence_key(capability: str, planned: datetime, timezone_name: str, revision: int) -> str:
    if planned.tzinfo is None:
        raise ValueError("Planned time requires a timezone")
    return f"{capability}:{revision}:{planned.astimezone(ZoneInfo(timezone_name)).strftime('%Y-%m-%dT%H:%M')}"
