"""Import AI-proposed profile updates and apply them only when the owner accepts.

Each update is validated with the same schema the edit page uses at import time (invalid
ones are reported, never stored) and again at acceptance, through the same service, so an
accepted change is exactly what a manual edit would have produced. Imports are idempotent:
the same payload is stored once per owner.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select

from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.models.base import utc_now
from backend.app.models.profile_proposal import ProfileUpdateProposal
from backend.app.schemas.education import EducationCreate
from backend.app.schemas.employment import EmploymentCreate
from backend.app.schemas.portfolio import ProjectCreate, SkillSelection
from backend.app.schemas.profile import ProfileUpdate
from backend.app.services.education import EducationService
from backend.app.services.employment import EmploymentService
from backend.app.services.portfolio import PortfolioService
from backend.app.services.profile import ApplicationProfileService

MAX_UPDATES_PER_FILE = 50


def _validate(kind: str, data: Any):
    if kind == "PROFILE":
        return ProfileUpdate.model_validate(data)
    if kind == "EDUCATION":
        return EducationCreate.model_validate(data)
    if kind == "EMPLOYMENT":
        return EmploymentCreate.model_validate(data)
    if kind == "PROJECT":
        return ProjectCreate.model_validate(data)
    if kind == "SKILLS":
        values = data.get("custom_values") if isinstance(data, dict) else None
        if not isinstance(values, list) or not values or set(data) - {"custom_values"}:
            raise ValueError("SKILLS needs exactly {\"custom_values\": [\"Skill\", ...]}")
        return SkillSelection.model_validate({"custom_values": values})
    raise ValueError(f"Unknown kind {kind!r}")


def _sha(kind: str, data: Any) -> str:
    return hashlib.sha256(json.dumps([kind, data], sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


class ProfileProposalService:
    @staticmethod
    def import_file(owner: UUID, source_agent: str, source_ref: str, document: dict, uow) -> dict:
        """Store valid updates from one ``ss-profile-update-v1`` document as PENDING."""

        if not isinstance(document, dict) or document.get("format") != "ss-profile-update-v1":
            raise ValueError("Not an ss-profile-update-v1 document")
        updates = document.get("updates")
        if not isinstance(updates, list) or not 1 <= len(updates) <= MAX_UPDATES_PER_FILE:
            raise ValueError(f"updates must be a list of 1-{MAX_UPDATES_PER_FILE} items")
        session = uow.session
        report = {"stored": 0, "duplicates": 0, "invalid": []}
        for index, update in enumerate(updates):
            kind = str((update or {}).get("kind", "")).upper()
            data = (update or {}).get("data")
            try:
                _validate(kind, data)
            except (ValidationError, ValueError) as exc:
                report["invalid"].append({"index": index, "kind": kind, "error": str(exc).splitlines()[0][:200]})
                continue
            digest = _sha(kind, data)
            if session.scalar(select(ProfileUpdateProposal.id).where(
                    ProfileUpdateProposal.user_id == owner, ProfileUpdateProposal.payload_sha256 == digest)):
                report["duplicates"] += 1
                continue
            session.add(ProfileUpdateProposal(user_id=owner, source_agent=source_agent[:20], source_ref=source_ref[:300],
                                              kind=kind, payload=data, payload_sha256=digest))
            report["stored"] += 1
        uow.commit()
        return report

    @staticmethod
    def list(owner: UUID, uow, status: str = "PENDING") -> list[ProfileUpdateProposal]:
        return list(uow.session.scalars(select(ProfileUpdateProposal).where(
            ProfileUpdateProposal.user_id == owner, ProfileUpdateProposal.status == status)
            .order_by(ProfileUpdateProposal.created_at, ProfileUpdateProposal.id).limit(200)))

    @staticmethod
    def _apply(owner: UUID, row: ProfileUpdateProposal, uow) -> None:
        values = _validate(row.kind, row.payload)
        if row.kind == "PROFILE":
            ApplicationProfileService.update(owner, values, uow)
        elif row.kind == "EDUCATION":
            EducationService.create(owner, values, uow)
        elif row.kind == "EMPLOYMENT":
            EmploymentService.create(owner, values, uow)
        elif row.kind == "PROJECT":
            PortfolioService.save_project(owner, values, uow)
        elif row.kind == "SKILLS":
            current = PortfolioService.skills(owner, uow)
            merged = list(current.custom_values)
            seen = {value.casefold() for value in merged}
            for value in values.custom_values:
                if value.casefold() not in seen:
                    merged.append(value)
                    seen.add(value.casefold())
            PortfolioService.skills(owner, uow, SkillSelection(skill_ids=current.skill_ids, custom_values=merged))

    @classmethod
    def decide(cls, owner: UUID, proposal_id: UUID, accept: bool, uow) -> ProfileUpdateProposal:
        session = uow.session
        row = session.scalar(select(ProfileUpdateProposal).where(
            ProfileUpdateProposal.id == proposal_id, ProfileUpdateProposal.user_id == owner).with_for_update())
        if row is None:
            raise StudentSuccessfulException(404, "PROPOSAL_NOT_FOUND", "Proposal not found")
        if row.status != "PENDING":
            return row
        if not accept:
            row.status, row.decided_at = "REJECTED", utc_now()
            uow.commit()
            return row
        try:
            cls._apply(owner, row, uow)
            row = session.get(ProfileUpdateProposal, proposal_id)
            row.status, row.error = "ACCEPTED", None
        except (StudentSuccessfulException, ValidationError, ValueError) as exc:
            uow.rollback()
            row = session.get(ProfileUpdateProposal, proposal_id)
            detail = exc.error_detail if isinstance(exc, StudentSuccessfulException) else str(exc).splitlines()[0]
            row.status, row.error = "FAILED", detail[:300]
        row.decided_at = utc_now()
        uow.commit()
        return row

    @classmethod
    def accept_all(cls, owner: UUID, uow) -> dict:
        result = {"accepted": 0, "failed": 0}
        for row in cls.list(owner, uow):
            decided = cls.decide(owner, row.id, True, uow)
            result["accepted" if decided.status == "ACCEPTED" else "failed"] += 1
        return result
