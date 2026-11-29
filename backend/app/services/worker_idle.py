"""Answer idle worker polls from memory so the database can scale to zero.

The local apply worker and reviewer poll every few minutes, day and night. Each poll used to
authenticate against the database, write ``last_seen_at`` and query the queue, so the Neon
compute never reached its five-minute idle suspend and ran around the clock.

Three small in-process memories remove that load without changing what any poll returns:

* tokens: a worker token checked against the database once is trusted from memory for up
  to an hour (expiry still checked every time; any revocation clears the memory);
* presence: heartbeats are remembered here and merged into every "last seen" reader, so a
  heartbeat needs no write;
* idleness: after a poll found nothing to do, the same poll is answered "nothing" from
  memory until something is committed through this API, or the clock hour turns (work
  written straight to the database by the daily runner is picked up within the hour, and
  every poller re-checks inside the same few minutes, so the compute wakes once an hour).

Everything is per process and empty after a restart, which only means one real check.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import event
from sqlalchemy.orm import Session

TOKEN_TTL_SECONDS = 3600.0

_lock = threading.Lock()
_generation = 0
_tokens: dict[str, tuple[CachedWorker, float]] = {}
_presence: dict[UUID, datetime] = {}  # token id -> last heartbeat
_idle: dict[tuple[UUID, str], tuple[int, int]] = {}  # (owner, kind) -> (generation, hour)


@dataclass(frozen=True)
class CachedWorker:
    id: UUID
    user_id: UUID
    capabilities: tuple[str, ...]
    expires_at: datetime | None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hour(moment: datetime) -> int:
    return int(moment.timestamp() // 3600)


# ------------------------------------------------------------------ tokens
def remember_token(token_sha256: str, row) -> None:
    worker = CachedWorker(row.id, row.user_id, tuple(row.capabilities or ()), row.expires_at)
    with _lock:
        _tokens[token_sha256] = (worker, _now().timestamp())


def cached_token(token_sha256: str) -> CachedWorker | None:
    with _lock:
        entry = _tokens.get(token_sha256)
    if entry is None:
        return None
    worker, stored = entry
    now = _now()
    if now.timestamp() - stored > TOKEN_TTL_SECONDS or (worker.expires_at is not None and worker.expires_at <= now):
        with _lock:
            _tokens.pop(token_sha256, None)
        return None
    return worker


def forget_tokens() -> None:
    with _lock:
        _tokens.clear()


# ---------------------------------------------------------------- presence
def mark_seen(token_id: UUID, when: datetime | None = None) -> datetime:
    when = when or _now()
    with _lock:
        _presence[token_id] = max(when, _presence.get(token_id, when))
    return when


def seen(token_id: UUID) -> datetime | None:
    with _lock:
        return _presence.get(token_id)


def latest(db_value: datetime | None, token_id: UUID) -> datetime | None:
    """The newer of the stored ``last_seen_at`` and a heartbeat only kept in memory."""
    memory = seen(token_id)
    if db_value is not None and db_value.tzinfo is None:
        db_value = db_value.replace(tzinfo=timezone.utc)
    return max((value for value in (db_value, memory) if value is not None), default=None)


# ---------------------------------------------------------------- idleness
def mark_idle(owner: UUID, kind: str) -> None:
    with _lock:
        _idle[(owner, kind)] = (_generation, _hour(_now()))


def known_idle(owner: UUID, kind: str) -> bool:
    with _lock:
        entry = _idle.get((owner, kind))
        return entry is not None and entry == (_generation, _hour(_now()))


def changed() -> None:
    """Something was written: the next poll of every kind checks the database again."""
    global _generation
    with _lock:
        _generation += 1
        _idle.clear()


def reset_for_tests() -> None:
    global _generation
    with _lock:
        _generation = 0
        _tokens.clear()
        _presence.clear()
        _idle.clear()


# Any commit that wrote rows (ORM flush or a bulk UPDATE/DELETE) may have created work.
@event.listens_for(Session, "after_flush")
def _note_flush(session, _context):
    if session.new or session.dirty or session.deleted:
        session.info["ss_wrote"] = True


@event.listens_for(Session, "do_orm_execute")
def _note_bulk(state):
    if state.is_update or state.is_delete or getattr(state, "is_insert", False):
        state.session.info["ss_wrote"] = True


@event.listens_for(Session, "after_commit")
def _after_commit(session):
    if session.info.pop("ss_wrote", False):
        changed()


@event.listens_for(Session, "after_rollback")
def _after_rollback(session):
    session.info.pop("ss_wrote", None)
