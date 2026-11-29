"""Untrusted shared candidates join existing canonical observations, never publish."""
from types import SimpleNamespace
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import select

from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.domain.contracts import content_hash
from backend.app.ingestion.identity import canonical_url_fingerprint
from backend.app.ingestion.job_scope import classify_job
from backend.app.ingestion.public_http import public_url
from backend.app.models.job import JobSourceObservation, NormalizedJob, published_eligible
from backend.app.models.platform import DiscoveryBatch, DiscoveryCandidate
from backend.app.models.user import User
from backend.app.schemas.platform import CandidateBatchRead, CandidateInput


class DiscoveryIntakeService:
    @staticmethod
    def ingest(owner, payload, uow, *, actor="USER"):
        session = uow.session
        session.scalar(select(User.id).where(User.id == owner).with_for_update())
        digest = content_hash(payload.model_dump(mode="json"))
        previous = session.scalar(select(DiscoveryBatch).where(DiscoveryBatch.user_id == owner, DiscoveryBatch.request_key == payload.request_key))
        if previous:
            if previous.payload_sha256 != digest:
                raise StudentSuccessfulException(409, "DISCOVERY_IDEMPOTENCY_CONFLICT", "Batch key was already used for different content")
            return CandidateBatchRead(id=previous.id, results=previous.results)
        batch = DiscoveryBatch(id=uuid4(), user_id=owner, request_key=payload.request_key, payload_sha256=digest, actor=actor)
        session.add(batch)
        session.flush()
        results, seen = [], set()
        for index, raw in enumerate(payload.items):
            try:
                item = CandidateInput.model_validate(raw)
                if item.discovery_id in seen:
                    raise ValueError("Duplicate discovery id within a batch")
                seen.add(item.discovery_id)
                public_url(item.source_url)
                target = public_url(item.application_url or item.source_url)
                identity = canonical_url_fingerprint(target)
            except (ValueError, ValidationError):
                results.append(dict(discovery_id=str(index), candidate_id=None, status="REJECTED", reason="INVALID_CANDIDATE", canonical_job_id=None))
                continue
            scope = classify_job(SimpleNamespace(title=item.title, role=item.role, locations=item.locations,
                description=item.evidence, employment_type=item.employment_type, career_level="UNSPECIFIED"))
            status, reason, linked = "UNVERIFIED", "OFFICIAL_VERIFICATION_REQUIRED", None
            if not scope.accepted:
                status = "REVIEW" if scope.reason == "CANADA_UNVERIFIED" else "REJECTED"
                reason = scope.reason
            else:
                matches = set(session.scalars(select(JobSourceObservation.canonical_job_id)
                    .join(NormalizedJob, NormalizedJob.id == JobSourceObservation.canonical_job_id)
                    .where(JobSourceObservation.application_url_fingerprint == identity,
                           JobSourceObservation.source_authority.in_(("OFFICIAL_ATS", "OFFICIAL_COMPANY")),
                           published_eligible(), NormalizedJob.is_active.is_(True))))
                if len(matches) == 1:
                    linked, status, reason = next(iter(matches)), "LINKED", "EXISTING_CANONICAL_OPPORTUNITY"
                elif len(matches) > 1:
                    status, reason = "REVIEW", "CONFLICTING_CANONICAL_IDENTITIES"
            row = DiscoveryCandidate(id=uuid4(), user_id=owner, batch_id=batch.id, discovery_id=item.discovery_id,
                identity_sha256=identity, source_url=item.source_url, application_url=item.application_url,
                title=item.title, company=item.company, facts=item.model_dump(mode="json"),
                status=status, reason=reason, canonical_job_id=linked)
            session.add(row)
            results.append(dict(discovery_id=item.discovery_id, candidate_id=str(row.id), status=status,
                                reason=reason, canonical_job_id=str(linked) if linked else None))
        batch.results = results
        session.flush()
        result = CandidateBatchRead(id=batch.id, results=results)
        uow.commit()
        return result
