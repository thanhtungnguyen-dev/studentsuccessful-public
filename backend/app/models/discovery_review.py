"""Private discovery Needs Review queue.

Open postings the pipeline could not verify from the official page (blocked, missing term,
missing evidence). These rows are never part of the job feed and never reach the public
bridge; only configured operator accounts can list them. The pipeline replaces the set on
each PostgreSQL sync, so a row disappears once the posting is verified, closed or rejected.
"""

from sqlalchemy import CheckConstraint, Column, DateTime, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID

from backend.app.models.base import Base, generate_uuid, utc_now


class DiscoveryReviewItem(Base):
    __tablename__ = "discovery_review_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid, server_default=text("gen_random_uuid()"))
    pipeline_job_key = Column(String(120), nullable=False, unique=True)
    employer = Column(String(200), nullable=False)
    role = Column(String(300), nullable=False)
    locations = Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    official_url = Column(String(2000), nullable=False)
    failure_reason = Column(String(100), nullable=False)
    missing_evidence = Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    evidence_summary = Column(Text, nullable=True)
    first_seen_at = Column(DateTime(timezone=True), nullable=True)
    last_attempt_at = Column(DateTime(timezone=True), nullable=True)
    synced_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))
    # The owner's call after checking the posting: APPROVE lets the pipeline publish and prepare it
    # on its next run; DISMISS drops it. The pipeline never overwrites these two columns.
    owner_decision = Column(String(20), nullable=True)
    owner_decided_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("official_url ~ '^https://'", name="ck_discovery_review_https"),
        CheckConstraint("owner_decision IS NULL OR owner_decision IN ('APPROVE', 'DISMISS')",
                        name="ck_discovery_review_owner_decision"),
        Index("idx_discovery_review_last_attempt", "last_attempt_at"),
    )


__all__ = ["DiscoveryReviewItem"]
