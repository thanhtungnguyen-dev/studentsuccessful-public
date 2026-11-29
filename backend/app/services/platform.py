"""One policy owner for pause, transfer reservations and disconnected readiness."""
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select

from backend.app.core.config import settings
from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.domain.scheduling import next_occurrence
from backend.app.models.automation import AutomationWorkerToken
from backend.app.models.base import utc_now
from backend.app.models.platform import PlatformPreference, TransferReservation
from backend.app.models.user import User
from backend.app.schemas.platform import PlatformSettingsRead
from backend.app.services import worker_idle


class PlatformService:
    @staticmethod
    def read(owner, session):
        row = session.get(PlatformPreference, owner)
        if row is not None:
            return PlatformSettingsRead.model_validate(row, from_attributes=True)
        return PlatformSettingsRead(version=0, paused=False, timezone=settings.PLATFORM_TIMEZONE,
                                    daily_bytes=settings.PLATFORM_DAILY_TRANSFER_BYTES,
                                    critical_bytes=settings.PLATFORM_CRITICAL_RESERVE_BYTES, schedules={})

    @staticmethod
    def update(owner, payload, uow):
        session = uow.session
        session.scalar(select(User.id).where(User.id == owner).with_for_update())
        row = session.get(PlatformPreference, owner)
        if (row.version if row else 0) != payload.expected_version:
            raise StudentSuccessfulException(409, "SETTINGS_VERSION_CONFLICT", "Settings changed elsewhere. Refresh and try again.")
        if row is None:
            row = PlatformPreference(user_id=owner, version=0)
            session.add(row)
        for key, value in payload.model_dump(mode="json", exclude={"expected_version"}).items():
            setattr(row, key, value)
        row.version += 1
        row.updated_at = utc_now()
        session.flush()
        result = PlatformService.read(owner, session)
        uow.commit()
        return result

    @staticmethod
    def paused(owner, session):
        return bool(session.scalar(select(PlatformPreference.paused).where(PlatformPreference.user_id == owner)))

    @staticmethod
    def used(owner, day, session):
        return int(session.scalar(select(func.coalesce(func.sum(case(
            (TransferReservation.state == "CANCELLED", 0),
            else_=func.coalesce(TransferReservation.actual_bytes, TransferReservation.reserved_bytes),
        )), 0)).where(TransferReservation.user_id == owner, TransferReservation.day == day)) or 0)

    @classmethod
    def reserve(cls, owner, request_key, amount, direction, critical, session):
        if not 0 <= amount <= 2147483647 or direction not in {"UPLOAD", "DOWNLOAD"} or not 1 <= len(request_key) <= 100:
            raise ValueError("Invalid transfer reservation")
        session.scalar(select(User.id).where(User.id == owner).with_for_update())
        old = session.scalar(select(TransferReservation).where(TransferReservation.user_id == owner, TransferReservation.request_key == request_key))
        if old is not None:
            if (old.reserved_bytes, old.direction, old.critical) != (amount, direction, critical):
                raise StudentSuccessfulException(409, "TRANSFER_IDEMPOTENCY_CONFLICT", "Transfer key already describes different bytes")
            return old
        policy = cls.read(owner, session)
        day = utc_now().astimezone(ZoneInfo(policy.timezone)).date()
        limit = policy.daily_bytes if critical else policy.daily_bytes - policy.critical_bytes
        if cls.used(owner, day, session) + amount > limit:
            raise StudentSuccessfulException(429, "TRANSFER_BUDGET_EXHAUSTED", "Optional transfer is paused until the budget resets")
        row = TransferReservation(user_id=owner, request_key=request_key, day=day, reserved_bytes=amount,
                                  direction=direction, critical=critical)
        session.add(row)
        session.flush()
        return row

    @staticmethod
    def settle(row, actual_bytes):
        if not 0 <= actual_bytes <= row.reserved_bytes:
            raise ValueError("Transfer cannot exceed its reserved bytes")
        if row.state == "SETTLED" and row.actual_bytes != actual_bytes:
            raise StudentSuccessfulException(409, "TRANSFER_ALREADY_SETTLED", "Transfer was settled with another byte count")
        if row.state == "CANCELLED":
            raise StudentSuccessfulException(409, "TRANSFER_CANCELLED", "Transfer was cancelled")
        row.actual_bytes = actual_bytes
        row.state = "SETTLED"

    @classmethod
    def readiness(cls, owner, session):
        policy = cls.read(owner, session)
        now = utc_now()
        workers = list(session.scalars(select(AutomationWorkerToken).where(
            AutomationWorkerToken.user_id == owner, AutomationWorkerToken.revoked_at.is_(None),
            (AutomationWorkerToken.expires_at.is_(None) | (AutomationWorkerToken.expires_at > now)),
        )))
        # A saved schedule or import token does not establish a working model or
        # mailbox connection. Real adapters are deliberately a later setup step.
        capabilities = []
        for name in ("DISCOVERY", "TAILOR", "REVIEW", "APPLY", "GMAIL"):
            intent = policy.schedules.get(name)
            seen = max((value for worker in workers if name in worker.capabilities
                        if (value := worker_idle.latest(worker.last_seen_at, worker.id))), default=None)
            state = "WORKER_READY" if seen and seen > now - timedelta(minutes=5) else "WORKER_STALE" if seen else "NOT_CONNECTED"
            capabilities.append(dict(capability=name, state="PAUSED" if policy.paused else state,
                last_seen_at=seen, next_planned_at=next_occurrence(now, policy.timezone, intent.times) if intent and intent.enabled else None,
                note="Local worker heartbeat only; model and mailbox sessions are not verified." if seen else "Connect and verify the local adapter later. Saved schedules do not run."))
        return dict(settings=policy, capabilities=capabilities,
                    platform_bytes_today=cls.used(owner, now.astimezone(ZoneInfo(policy.timezone)).date(), session),
                    provider_budget_bytes=settings.PLATFORM_MONTHLY_PROVIDER_BYTES)
