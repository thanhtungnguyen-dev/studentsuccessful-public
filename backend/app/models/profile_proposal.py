"""Profile updates proposed by an outside AI, waiting for the owner's one-click decision.

An AI commits an ``ss-profile-update-v1`` file to the owner's private inbox repository; the
owner's local runner imports it here. Nothing changes in the profile until the owner accepts,
and acceptance goes through the same validated services the edit pages use.
"""

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from backend.app.models.base import Base, generate_uuid, utc_now

PROPOSAL_KINDS = ("PROFILE", "EDUCATION", "EMPLOYMENT", "PROJECT", "SKILLS")
PROPOSAL_STATUSES = ("PENDING", "ACCEPTED", "REJECTED", "FAILED")


class ProfileUpdateProposal(Base):
    __tablename__ = "profile_update_proposals"

    id = Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid, server_default=text("gen_random_uuid()"))
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    source_agent = Column(String(20), nullable=False)
    source_ref = Column(String(300), nullable=False)
    kind = Column(String(20), nullable=False)
    payload = Column(JSONB, nullable=False)
    payload_sha256 = Column(CHAR(64), nullable=False)
    status = Column(String(20), nullable=False, default="PENDING", server_default=text("'PENDING'"))
    error = Column(String(300), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, server_default=text("CURRENT_TIMESTAMP"))
    decided_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("kind IN ('PROFILE', 'EDUCATION', 'EMPLOYMENT', 'PROJECT', 'SKILLS')", name="ck_profile_proposal_kind"),
        CheckConstraint("status IN ('PENDING', 'ACCEPTED', 'REJECTED', 'FAILED')", name="ck_profile_proposal_status"),
        CheckConstraint("payload_sha256 ~ '^[0-9a-f]{64}$'", name="ck_profile_proposal_hash"),
        UniqueConstraint("user_id", "payload_sha256", name="uq_profile_proposal_payload"),
        Index("idx_profile_proposals_user_status", "user_id", "status", "created_at"),
    )


__all__ = ["ProfileUpdateProposal", "PROPOSAL_KINDS", "PROPOSAL_STATUSES"]
