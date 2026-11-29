"""Conservative canonical-job resolution over independently observed sources."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import load_only

from backend.app.core.config import settings
from backend.app.ingestion.deadlines_v1 import deadline_upper_bound
from backend.app.ingestion.identity import CanonicalIdentityConflict, canonical_url_fingerprint
from backend.app.ingestion.job_scope import POLICY_VERSION, EligibilityStatus
from backend.app.ingestion.job_scope import evaluate as evaluate_eligibility
from backend.app.ingestion.normalization import resolve_location
from backend.app.models.job import (
    JobEducationRequirement,
    JobEligibilityRequirement,
    JobIndustry,
    JobLifecycle,
    JobLocation,
    JobSkillRequirement,
    JobSourceAuthority,
    JobSourceObservation,
    JobSourceRecord,
    NormalizedJob,
)
from backend.app.repositories.job_ingestion import JobIngestionRepository
from backend.app.services.job_alerts import JobAlertService

if TYPE_CHECKING:
    from backend.app.services.job_ingestion import PreparedJob


_AUTHORITY_RANK = {
    JobSourceAuthority.OFFICIAL_COMPANY: 1,
    JobSourceAuthority.OFFICIAL_ATS: 0,
    JobSourceAuthority.TRUSTED_STRUCTURED: 2,
    JobSourceAuthority.TRUSTED_AGGREGATOR: 3,
    JobSourceAuthority.UNKNOWN: 4,
}
_UNKNOWN = "UNSPECIFIED"


def normalize_source_authority(value: object) -> str:
    """Return an explicit generic authority class, never an adapter-family guess."""

    if isinstance(value, str) and value in _AUTHORITY_RANK:
        return value
    return JobSourceAuthority.UNKNOWN


def company_title_location_fingerprint(
    company_id: object,
    title: str,
    locations: tuple[str, ...],
) -> str | None:
    """Return strong exact identity only when structured location is known."""

    normalized_locations = tuple(
        sorted({" ".join(value.split()).casefold() for value in locations if value.strip()})
    )
    if not normalized_locations:
        return None
    normalized_title = " ".join(title.split()).casefold()
    value = "\x1f".join((str(company_id), normalized_title, *normalized_locations))
    return _fingerprint(value)


def _fingerprint(value: str) -> str:
    """Return a portable 64-character deterministic key for indexed identity."""

    encoded = value.encode("utf-8")
    return hashlib.md5(encoded).hexdigest() + hashlib.md5(b"phase20:" + encoded).hexdigest()


def _projection(item: PreparedJob) -> dict[str, object]:
    return {
        "hours_type": item.dto.hours_type,
        **(
            {"metadata": item.dto.metadata.model_dump(exclude_none=True)}
            if item.dto.metadata is not None
            else {}
        ),
        "locations": list(item.dto.locations),
        "industry_ids": [str(value) for value in item.industry_ids],
        "skills": [
            {
                "skill_id": str(skill_id),
                "importance": importance,
                "description": description,
            }
            for skill_id, importance, description in item.skill_requirements
        ],
        "education": [
            {
                "degree_level": value["degree_level"],
                "target_grad_start": (
                    value["target_grad_start"].isoformat()
                    if value["target_grad_start"] is not None
                    else None
                ),
                "target_grad_end": (
                    value["target_grad_end"].isoformat()
                    if value["target_grad_end"] is not None
                    else None
                ),
            }
            for value in item.education_requirements
        ],
        "eligibility": [dict(value) for value in item.eligibility_requirements],
    }


def _authority_rank(observation: JobSourceObservation) -> int:
    return _AUTHORITY_RANK.get(
        observation.source_authority, _AUTHORITY_RANK[JobSourceAuthority.UNKNOWN]
    )


def _ranking_key(observation: JobSourceObservation) -> tuple[int, int, float, str]:
    """Prefer authority, then completeness, then a deterministic source revision."""

    completeness = sum(
        (
            bool(observation.description),
            observation.employment_type != _UNKNOWN,
            observation.work_mode != _UNKNOWN,
            observation.posted_at is not None,
        )
    )
    revision = observation.source_updated_at or observation.last_verified_at
    revision_seconds = revision.timestamp() if revision is not None else 0.0
    return (_authority_rank(observation), -completeness, -revision_seconds, str(observation.id))


def _first_known(
    observations: tuple[JobSourceObservation, ...],
    attribute: str,
    *,
    unknown: str | None = None,
):
    for observation in observations:
        value = getattr(observation, attribute)
        if value is not None and value != unknown:
            return value
    return None


def _projection_values(projection: dict[str, object] | None, key: str) -> list[object] | None:
    if not projection:
        return None
    value = projection.get(key)
    return value if isinstance(value, list) else None


@dataclass(frozen=True)
class CanonicalJobUpsert:
    """Write outcome used only for small per-source operational metrics."""

    job: NormalizedJob
    canonical_created: bool
    source_observation_created: bool


class CanonicalJobService:
    """Resolve user-visible jobs while retaining every source observation."""

    @staticmethod
    def upsert_source_observation(
        item: PreparedJob,
        source,
        repository: JobIngestionRepository,
        session,
        now: datetime,
        *,
        trusted_observed_at: datetime | None = None,
    ) -> CanonicalJobUpsert:
        observed_at = trusted_observed_at or now
        source_fingerprint = canonical_url_fingerprint(item.dto.source_url)
        application_fingerprint = canonical_url_fingerprint(item.dto.application_url)
        exact_fingerprint = company_title_location_fingerprint(
            item.company_id, item.dto.title, item.dto.locations
        )
        provider_identity = item.dto.provider_job_identity
        fingerprint_lock_set = (source_fingerprint, application_fingerprint) + (
            (exact_fingerprint,) if exact_fingerprint is not None else ()
        ) + (
            (_fingerprint(f"provider:{item.company_id}:{provider_identity}"),)
            if provider_identity is not None else ()
        )
        repository.lock_deduplication_fingerprints(fingerprint_lock_set)

        observation = repository.observation_for_source_for_update(source.id)
        canonical_created = False
        source_observation_created = False
        if observation is None:
            source_observation_created = True
            candidates = repository.observations_matching_fingerprints_for_update(
                application_url_fingerprint=application_fingerprint,
                source_url_fingerprint=source_fingerprint,
                company_title_location_fingerprint=exact_fingerprint,
                provider_job_identity=provider_identity,
                company_id=item.company_id,
            )
            canonical_job = CanonicalJobService._matched_canonical(
                candidates,
                source_fingerprint=source_fingerprint,
                application_fingerprint=application_fingerprint,
                exact_fingerprint=exact_fingerprint,
                repository=repository,
                incoming_url=item.dto.application_url,
                incoming_secondary=adapter_is_secondary(item.dto.adapter_key),
                provider_job_identity=provider_identity,
                company_id=item.company_id,
            )
            if canonical_job is None:
                canonical_created = True
                canonical_job = NormalizedJob(
                    job_source_record_id=source.id,
                    company_id=item.company_id,
                    role_id=item.role_id,
                    title=item.dto.title,
                    description=item.dto.description,
                    employment_type=item.dto.employment_type,
                    career_level=item.dto.career_level,
                    work_mode=item.dto.work_mode,
                    application_url=item.dto.application_url,
                    current_payload_hash_sha256=item.payload_hash,
                    discovered_at=now,
                    first_seen_at=observed_at,
                    last_seen_at=observed_at,
                    last_verified_at=observed_at,
                    canonical_updated_at=now,
                )
                session.add(canonical_job)
                session.flush()
            observation = JobSourceObservation(
                canonical_job_id=canonical_job.id,
                job_source_record_id=source.id,
                first_seen_at=observed_at,
            )
            session.add(observation)
        else:
            canonical_job = repository.canonical_job_for_update(observation.canonical_job_id)
            if canonical_job is None:
                raise RuntimeError("source observation has no canonical job")

        if (observation.last_verified_at is not None
                and observed_at < observation.last_verified_at):
            # Offline bridge retries may arrive after a newer live collection.
            # Preserve the stronger current facts, relationship and lifecycle;
            # the raw historical snapshot remains available for provenance.
            return CanonicalJobUpsert(canonical_job, False, False)
        if (trusted_observed_at is not None and observation.last_verified_at == observed_at
                and observation.current_payload_hash_sha256 != item.payload_hash):
            raise CanonicalIdentityConflict("Conflicting payloads share an observation timestamp; review required")

        previous_term = (observation.fact_projection or {}).get("metadata", {}).get("term")
        incoming_term = item.dto.metadata.term if item.dto.metadata else None
        if previous_term and incoming_term and previous_term.casefold().strip() != incoming_term.casefold().strip():
            raise CanonicalIdentityConflict("Requisition term changed; review before replacing an existing opportunity")
        CanonicalJobService._apply_source_facts(
            observation,
            item,
            source_fingerprint=source_fingerprint,
            application_fingerprint=application_fingerprint,
            exact_fingerprint=exact_fingerprint,
            now=now,
            observed_at=observed_at,
        )
        session.flush()
        CanonicalJobService.resolve_canonical(canonical_job, repository, session, now)
        if canonical_created:
            # New-job alert events share this ingestion transaction. A duplicate
            # source observation never reaches this path.
            JobAlertService.evaluate_new_canonical_job(canonical_job.id, session, now)
        return CanonicalJobUpsert(
            job=canonical_job,
            canonical_created=canonical_created,
            source_observation_created=source_observation_created,
        )

    @staticmethod
    def record_successful_source_refresh(
        source_adapter: str,
        observed_external_ids: tuple[str, ...],
        repository: JobIngestionRepository,
        session,
        completed_at: datetime,
    ) -> None:
        """Apply absence evidence only after a complete, successful source listing."""

        # Structured imports supply positive evidence, never complete inventories.
        if source_adapter in {"linkedin", "indeed", "intern_insider"}:
            return
        affected_canonical_ids: set[object] = set()
        for observation in repository.observations_absent_from_successful_source_refresh_for_update(
            source_adapter,
            observed_external_ids,
        ):
            if observation.explicitly_closed:
                continue
            observation.consecutive_absent_successes += 1
            observation.last_absent_at = completed_at
            observation.updated_at = completed_at
            affected_canonical_ids.add(observation.canonical_job_id)
        for canonical_job_id in sorted(affected_canonical_ids, key=str):
            canonical_job = repository.canonical_job_for_update(canonical_job_id)
            if canonical_job is not None:
                CanonicalJobService.resolve_canonical(
                    canonical_job, repository, session, completed_at
                )

    @staticmethod
    def record_not_modified_source_refresh(source_adapter, repository, session, completed_at):
        """Renew known official members of a validator-bound complete listing.

        No membership is inferred for closed/absent observations. Keyset batches
        avoid a full source-description transfer, and recent observations need
        no write. The caller must establish that a whole-listing validator was
        actually sent; an unsolicited 304 cannot establish job freshness.
        """
        minimum_hours = getattr(settings, "JOB_VERIFICATION_REFRESH_MIN_HOURS", 6)
        cutoff = completed_at - timedelta(hours=minimum_hours)
        cursor, refreshed = None, 0
        while True:
            query = (select(JobSourceObservation).options(load_only(
                    JobSourceObservation.id, JobSourceObservation.canonical_job_id,
                    JobSourceObservation.last_verified_at, JobSourceObservation.last_seen_at,
                    JobSourceObservation.updated_at,
                ))
                .join(JobSourceRecord, JobSourceRecord.id == JobSourceObservation.job_source_record_id)
                .where(JobSourceRecord.source_adapter == source_adapter,
                       JobSourceObservation.source_authority.in_(("OFFICIAL_ATS", "OFFICIAL_COMPANY")),
                       JobSourceObservation.explicitly_closed.is_(False),
                       JobSourceObservation.consecutive_absent_successes == 0,
                       JobSourceObservation.last_verified_at < cutoff)
                .order_by(JobSourceObservation.id).limit(200).with_for_update())
            if cursor is not None:
                query = query.where(JobSourceObservation.id > cursor)
            rows = session.scalars(query).all()
            if not rows:
                break
            affected = {}
            for row in rows:
                row.last_verified_at = completed_at
                row.last_seen_at = completed_at
                row.updated_at = completed_at
                affected.setdefault(row.canonical_job_id, []).append(str(row.id))
            session.flush()
            # A selected proof under the same frozen content policy needs only
            # timestamp renewal. Do not retransmit all cached job descriptions
            # for every successful conditional poll. A changed proof/policy
            # takes the normal full canonical resolver instead.
            metadata = session.execute(select(
                NormalizedJob.id, NormalizedJob.scope_eligible,
                NormalizedJob.scope_policy_version, NormalizedJob.lifecycle,
                NormalizedJob.scope_application_deadline_at,
                NormalizedJob.field_provenance["scope"].astext.label("proof_id"),
            ).where(NormalizedJob.id.in_(affected)).order_by(NormalizedJob.id).with_for_update()).all()
            fast = {row.id for row in metadata if row.scope_eligible is True
                    and row.scope_policy_version == POLICY_VERSION
                    and row.lifecycle == JobLifecycle.ACTIVE
                    and (row.scope_application_deadline_at is None
                         or row.scope_application_deadline_at > completed_at)
                    and len(affected[row.id]) == 1 and row.proof_id == affected[row.id][0]}
            if fast:
                session.execute(update(NormalizedJob).where(NormalizedJob.id.in_(fast)).values(
                    scope_verified_at=completed_at, canonical_updated_at=completed_at,
                    last_seen_at=func.greatest(NormalizedJob.last_seen_at, completed_at),
                    last_verified_at=func.greatest(NormalizedJob.last_verified_at, completed_at),
                ))
            for job_id in sorted(set(affected) - fast, key=str):
                job = repository.canonical_job_for_update(job_id)
                if job is not None:
                    CanonicalJobService.resolve_canonical(job, repository, session, completed_at)
            refreshed += len(rows)
            cursor = rows[-1].id
        return refreshed

    @staticmethod
    def resolve_canonical(
        canonical_job: NormalizedJob,
        repository: JobIngestionRepository,
        session,
        now: datetime,
    ) -> None:
        observations = repository.observations_for_canonical_for_update(canonical_job.id)
        if not observations:
            return
        canonical_job.last_seen_at = max(
            observation.last_seen_at for observation in observations if observation.last_seen_at
        )
        canonical_job.last_verified_at = max(
            observation.last_verified_at
            for observation in observations
            if observation.last_verified_at
        )

        # Existing catalog rows may predate provider-level identities. Learning
        # that two canonical rows share one official requisition quarantines
        # both; source history and user-owned associations are never merged or
        # deleted automatically. The indexed check keeps later refreshes from
        # reopening either row until the conflict is explicitly reconciled.
        conflicts: set[object] = set()
        for identity, company_id in {
            (o.provider_job_identity, o.company_id) for o in observations
            if o.source_authority == JobSourceAuthority.OFFICIAL_ATS and o.provider_job_identity
        }:
            ids = repository.canonical_ids_for_provider_identity(identity, company_id)
            if len(ids) > 1:
                conflicts.update(ids)
        if conflicts:
            for job_id in sorted(conflicts, key=str):
                job = canonical_job if job_id == canonical_job.id else repository.canonical_job_for_update(job_id)
                if job is None:
                    continue
                job.scope_eligible = False
                job.scope_reason = "PROVIDER_IDENTITY_CONFLICT"
                job.scope_policy_version = POLICY_VERSION
                job.scope_verified_at = None
                job.scope_application_deadline_at = None
                job.field_provenance = {
                    key: value for key, value in (job.field_provenance or {}).items() if key != "scope"
                }
                job.canonical_updated_at = now
                CanonicalJobService._set_lifecycle(job, JobLifecycle.STALE, now)
            return

        lifecycle_observations = (
            tuple(o for o in observations if _authority_rank(o) <= 1) or observations
        )

        closures = tuple(o for o in lifecycle_observations
                         if o.explicitly_closed and _authority_rank(o) <= 1)
        current_official = tuple(o for o in lifecycle_observations
                                 if not o.explicitly_closed and _authority_rank(o) <= 1
                                 and o.consecutive_absent_successes == 0)
        supporting = tuple(
            sorted(
                (
                    observation
                    for observation in observations
                    if not observation.explicitly_closed
                    and observation.consecutive_absent_successes == 0
                ),
                key=_ranking_key,
            )
        )
        if closures:
            # An old alias remains part of source history, but cannot veto a
            # newer official reopening of the same application identity. These
            # are observation times, never untrusted vendor "updated" dates.
            latest_closure = max(o.last_verified_at for o in closures)
            latest_active = max((o.last_verified_at for o in current_official), default=None)
            if latest_active is None or latest_closure > latest_active:
                CanonicalJobService._set_lifecycle(canonical_job, JobLifecycle.CLOSED, now)
                return
            if latest_closure == latest_active:
                canonical_job.scope_eligible = False
                canonical_job.scope_reason = "CONFLICTING_OFFICIAL_STATUS"
                canonical_job.scope_policy_version = POLICY_VERSION
                canonical_job.scope_verified_at = None
                canonical_job.scope_application_deadline_at = None
                canonical_job.field_provenance = {
                    key: value for key, value in (canonical_job.field_provenance or {}).items()
                    if key != "scope"
                }
                canonical_job.canonical_updated_at = now
                CanonicalJobService._set_lifecycle(canonical_job, JobLifecycle.STALE, now)
                return
        lifecycle_supporting = any(
            not o.explicitly_closed and o.consecutive_absent_successes == 0
            for o in lifecycle_observations
        )
        if supporting and lifecycle_supporting:
            CanonicalJobService._apply_resolved_presentation(
                canonical_job, supporting, session, now
            )
            CanonicalJobService._set_lifecycle(canonical_job, JobLifecycle.ACTIVE, now)
            return

        close_after = max(2, settings.JOB_CLOSE_AFTER_SUCCESSFUL_ABSENCES)
        all_absent_after_grace = all(
            observation.consecutive_absent_successes >= close_after
            for observation in lifecycle_observations
        )
        CanonicalJobService._set_lifecycle(
            canonical_job,
            JobLifecycle.CLOSED if all_absent_after_grace else JobLifecycle.STALE,
            now,
        )

    @staticmethod
    def _matched_canonical(
        candidates: tuple[JobSourceObservation, ...],
        *,
        source_fingerprint: str,
        application_fingerprint: str,
        exact_fingerprint: str | None,
        repository: JobIngestionRepository,
        incoming_url: str | None = None,
        incoming_secondary: bool = False,
        provider_job_identity: str | None = None,
        company_id: object | None = None,
    ) -> NormalizedJob | None:
        # Same title/company/city and shared source pages are candidate signals.
        # Attach only a job-specific application identity or the official
        # provider's stable requisition ID, bound to one board and company.
        matches = {candidate.canonical_job_id for candidate in candidates
                   if candidate.application_url_fingerprint == application_fingerprint
                   or (provider_job_identity is not None
                       and candidate.provider_job_identity == provider_job_identity
                       and candidate.company_id == company_id
                       and candidate.source_authority == JobSourceAuthority.OFFICIAL_ATS)}
        if len(matches) > 1:
            raise CanonicalIdentityConflict("Multiple canonical jobs share this application identity; review required")
        return repository.canonical_job_for_update(next(iter(matches))) if matches else None

    @staticmethod
    def _apply_source_facts(
        observation: JobSourceObservation,
        item: PreparedJob,
        *,
        source_fingerprint: str,
        application_fingerprint: str,
        exact_fingerprint: str | None,
        now: datetime,
        observed_at: datetime,
    ) -> None:
        from sqlalchemy.dialects.postgresql import insert

        from backend.app.models.intelligence import JobChangeEvent

        previous = observation.current_payload_hash_sha256
        changes = [
            field
            for field in ("title", "description", "employment_type", "work_mode", "application_url")
            if getattr(observation, field) != getattr(item.dto, field)
        ]
        if observation.fact_projection != _projection(item):
            changes.append("requirements_or_locations")
        if observation.explicitly_closed != (item.dto.source_status == "CLOSED"):
            changes.append("closure_or_reopening")
        if previous and changes:
            key = hashlib.sha256(
                f"{observation.id}:{previous}:{item.payload_hash}:{observation.updated_at}".encode()
            ).hexdigest()
            from sqlalchemy.orm import object_session

            object_session(observation).execute(
                insert(JobChangeEvent)
                .values(
                    event_key=key,
                    job_id=observation.canonical_job_id,
                    observation_id=observation.id,
                    previous_hash=previous,
                    current_hash=item.payload_hash,
                    changed_fields=changes,
                    observed_at=now,
                )
                .on_conflict_do_nothing()
            )
        observation.source_authority = item.source_authority
        if item.dto.provider_job_identity is not None:
            observation.provider_job_identity = item.dto.provider_job_identity
        observation.source_url = item.dto.source_url
        observation.application_url = item.dto.application_url
        observation.source_url_fingerprint = source_fingerprint
        observation.application_url_fingerprint = application_fingerprint
        observation.company_title_location_fingerprint = exact_fingerprint
        observation.company_id = item.company_id
        observation.role_id = item.role_id
        observation.title = item.dto.title
        observation.description = item.dto.description
        observation.employment_type = item.dto.employment_type
        observation.career_level = item.dto.career_level
        observation.work_mode = item.dto.work_mode
        observation.posted_at = item.dto.posted_at
        observation.source_updated_at = item.dto.source_updated_at
        observation.fact_projection = _projection(item)
        observation.current_payload_hash_sha256 = item.payload_hash
        observation.last_seen_at = observed_at
        observation.last_verified_at = observed_at
        observation.consecutive_absent_successes = 0
        observation.last_absent_at = None
        observation.explicitly_closed = item.dto.source_status == "CLOSED"
        observation.closed_at = observed_at if observation.explicitly_closed else None
        observation.updated_at = now

    @staticmethod
    def _apply_resolved_presentation(
        canonical_job: NormalizedJob,
        observations: tuple[JobSourceObservation, ...],
        session,
        now: datetime,
    ) -> None:
        previous_scope = (
            getattr(canonical_job, "scope_eligible", None),
            getattr(canonical_job, "scope_reason", None),
            getattr(canonical_job, "scope_policy_version", None),
            (getattr(canonical_job, "field_provenance", None) or {}).get("scope"),
            getattr(canonical_job, "scope_verified_at", None),
            getattr(canonical_job, "scope_application_deadline_at", None),
        )
        primary = observations[0]
        application_source = min(
            observations,
            key=lambda observation: (
                _authority_rank(observation),
                CanonicalJobService._apply_quality(observation),
                _ranking_key(observation),
            ),
        )
        projection_source = next(
            (
                observation
                for observation in observations
                if observation.fact_projection is not None
            ),
            None,
        )
        projection = projection_source.fact_projection if projection_source is not None else None
        desired_locations = _projection_values(projection, "locations")
        desired_skills = _projection_values(projection, "skills")
        desired_education = _projection_values(projection, "education")
        desired_eligibility = _projection_values(projection, "eligibility")
        desired_industries = _projection_values(projection, "industry_ids")

        description = _first_known(observations, "description")
        employment_type = (
            _first_known(observations, "employment_type", unknown=_UNKNOWN) or _UNKNOWN
        )
        career_level = _first_known(observations, "career_level", unknown=_UNKNOWN) or _UNKNOWN
        work_mode = _first_known(observations, "work_mode", unknown=_UNKNOWN) or _UNKNOWN
        posted_at = _first_known(observations, "posted_at")
        last_seen_at = max(
            observation.last_seen_at for observation in observations if observation.last_seen_at
        )
        last_verified_at = max(
            observation.last_verified_at
            for observation in observations
            if observation.last_verified_at
        )

        presentation_changed = CanonicalJobService._presentation_changed(
            canonical_job,
            primary=primary,
            application_source=application_source,
            description=description,
            employment_type=employment_type,
            career_level=career_level,
            work_mode=work_mode,
            posted_at=posted_at,
            projection=projection,
            session=session,
        )
        provenance = {
            "title": str(primary.id),
            "company": str(primary.id),
            "role": str(primary.id),
            "application_url": str(application_source.id),
        }
        for field in ("description", "employment_type", "career_level", "work_mode", "posted_at"):
            owner = next(
                (obs for obs in observations if getattr(obs, field) not in {None, _UNKNOWN}), None
            )
            if owner:
                provenance[field] = str(owner.id)
        if projection_source:
            provenance["requirements_and_locations"] = str(projection_source.id)
        metadata = supplemental_metadata(observations)
        for field, value in metadata.items():
            provenance["metadata." + field] = value["observation_id"]
        if "discovery_agents" in metadata:
            provenance["discovery_agents"] = list(metadata["discovery_agents"]["value"])
        if "verification_evidence" in metadata:
            provenance["verification_evidence"] = metadata["verification_evidence"]["value"]
        # Presentation may retain an older useful description. Publication must
        # instead use one current official observation, without filling missing
        # country, term or undergraduate facts from AI or older observations.
        official = [obs for obs in observations if obs.source_authority in {
            JobSourceAuthority.OFFICIAL_ATS, JobSourceAuthority.OFFICIAL_COMPANY,
        } and not getattr(obs, "explicitly_closed", False)
            and getattr(obs, "consecutive_absent_successes", 0) == 0]
        proof = min(official, key=lambda obs: (
            -(obs.last_verified_at.timestamp() if obs.last_verified_at else 0),
            -(obs.source_updated_at.timestamp() if obs.source_updated_at else 0),
            0 if obs.source_authority == JobSourceAuthority.OFFICIAL_COMPANY else 1,
            str(obs.id),
        )) if official else None
        if proof is None:
            from backend.app.ingestion.eligibility_v5 import EligibilityDecision

            scope = EligibilityDecision(
                EligibilityStatus.NEEDS_VERIFICATION, "REVERIFY_REQUIRED", "UNKNOWN", False,
                "UNKNOWN", employment_type, career_level, False, POLICY_VERSION,
            )
        else:
            proof_projection = proof.fact_projection or {}
            proof_metadata = proof_projection.get("metadata") or {}
            scope = evaluate_eligibility(SimpleNamespace(
                title=proof.title, role="Unspecified", employment_type=proof.employment_type,
                career_level=proof.career_level, description=proof.description,
                locations=tuple(_projection_values(proof_projection, "locations") or ()),
                term_evidence=proof_metadata.get("term"), duration=proof_metadata.get("duration"),
                qualification_evidence=proof_metadata.get("graduation_eligibility"),
                eligibility_requirements=_projection_values(proof_projection, "eligibility"),
                metadata=proof_metadata,
            ))
            provenance["scope"] = str(proof.id)
        canonical_job.hours_type = next(((obs.fact_projection or {}).get("hours_type") for obs in observations if (obs.fact_projection or {}).get("hours_type") in {"FULL_TIME", "PART_TIME"}), "UNSPECIFIED")
        canonical_job.scope_eligible = scope.eligible
        canonical_job.scope_reason = scope.reason
        canonical_job.scope_policy_version = POLICY_VERSION
        canonical_job.scope_verified_at = proof.last_verified_at if proof is not None else None
        canonical_job.scope_application_deadline_at = (
            deadline_upper_bound((proof.fact_projection or {}).get("metadata", {}).get("deadline"))
            if proof is not None else None
        )
        canonical_job.field_provenance = provenance
        canonical_job.company_id = primary.company_id
        canonical_job.role_id = primary.role_id
        canonical_job.title = primary.title
        canonical_job.description = description
        canonical_job.employment_type = employment_type
        canonical_job.career_level = career_level
        canonical_job.work_mode = work_mode
        canonical_job.application_url = application_source.application_url
        canonical_job.posted_at = posted_at
        canonical_job.current_payload_hash_sha256 = primary.current_payload_hash_sha256
        canonical_job.canonical_source_observation_id = primary.id
        canonical_job.application_source_observation_id = application_source.id
        canonical_job.last_seen_at = last_seen_at
        canonical_job.last_verified_at = last_verified_at
        current_scope = (
            canonical_job.scope_eligible, canonical_job.scope_reason, canonical_job.scope_policy_version,
            provenance.get("scope"), canonical_job.scope_verified_at,
            canonical_job.scope_application_deadline_at,
        )
        if presentation_changed:
            if projection is not None:
                CanonicalJobService._replace_requirements(
                    canonical_job.id,
                    session,
                    locations=desired_locations or [],
                    industry_ids=desired_industries or [],
                    skills=desired_skills or [],
                    education=desired_education or [],
                    eligibility=desired_eligibility or [],
                )
        if presentation_changed or current_scope != previous_scope:
            canonical_job.canonical_updated_at = now

    @staticmethod
    def _apply_quality(observation: JobSourceObservation) -> int:
        if _authority_rank(observation) <= _AUTHORITY_RANK[JobSourceAuthority.OFFICIAL_COMPANY]:
            return (
                0
                if (observation.application_url_fingerprint != observation.source_url_fingerprint)
                else 1
            )
        if observation.source_authority == JobSourceAuthority.TRUSTED_STRUCTURED:
            return 3
        if observation.source_authority == JobSourceAuthority.TRUSTED_AGGREGATOR:
            return 4
        return 5

    @staticmethod
    def _presentation_changed(
        canonical_job: NormalizedJob,
        *,
        primary: JobSourceObservation,
        application_source: JobSourceObservation,
        description: str | None,
        employment_type: str,
        career_level: str,
        work_mode: str,
        posted_at: datetime | None,
        projection: dict[str, object] | None,
        session,
    ) -> bool:
        fields_changed = (
            canonical_job.company_id != primary.company_id
            or canonical_job.role_id != primary.role_id
            or canonical_job.title != primary.title
            or canonical_job.description != description
            or canonical_job.employment_type != employment_type
            or canonical_job.career_level != career_level
            or canonical_job.work_mode != work_mode
            or canonical_job.application_url != application_source.application_url
            or canonical_job.posted_at != posted_at
            or canonical_job.canonical_source_observation_id != primary.id
            or canonical_job.application_source_observation_id != application_source.id
        )
        if fields_changed or projection is None:
            return fields_changed
        return CanonicalJobService._current_projection(
            canonical_job.id, session
        ) != CanonicalJobService._normalized_projection(projection)

    @staticmethod
    def _current_projection(job_id, session) -> dict[str, object]:
        return {
            "locations": list(
                session.scalars(
                    select(JobLocation.location_raw)
                    .where(JobLocation.job_id == job_id)
                    .order_by(JobLocation.location_raw, JobLocation.id)
                )
            ),
            "industry_ids": [
                str(value)
                for value in session.scalars(
                    select(JobIndustry.industry_id)
                    .where(JobIndustry.job_id == job_id)
                    .order_by(JobIndustry.industry_id)
                )
            ],
            "skills": [
                {
                    "skill_id": str(row.skill_id),
                    "importance": row.importance,
                    "description": row.description,
                }
                for row in session.execute(
                    select(
                        JobSkillRequirement.skill_id,
                        JobSkillRequirement.importance,
                        JobSkillRequirement.description,
                    )
                    .where(JobSkillRequirement.job_id == job_id)
                    .order_by(JobSkillRequirement.skill_id)
                )
            ],
            "education": [
                {
                    "degree_level": row.degree_level,
                    "target_grad_start": (
                        row.target_grad_start.isoformat()
                        if row.target_grad_start is not None
                        else None
                    ),
                    "target_grad_end": (
                        row.target_grad_end.isoformat() if row.target_grad_end is not None else None
                    ),
                }
                for row in session.execute(
                    select(
                        JobEducationRequirement.degree_level,
                        JobEducationRequirement.target_grad_start,
                        JobEducationRequirement.target_grad_end,
                    )
                    .where(JobEducationRequirement.job_id == job_id)
                    .order_by(
                        JobEducationRequirement.degree_level,
                        JobEducationRequirement.target_grad_start,
                        JobEducationRequirement.target_grad_end,
                    )
                )
            ],
            "eligibility": [
                {
                    "requirement_type": row.requirement_type,
                    "value": row.value,
                    "description": row.description,
                }
                for row in session.execute(
                    select(
                        JobEligibilityRequirement.requirement_type,
                        JobEligibilityRequirement.value,
                        JobEligibilityRequirement.description,
                    )
                    .where(JobEligibilityRequirement.job_id == job_id)
                    .order_by(
                        JobEligibilityRequirement.requirement_type,
                        JobEligibilityRequirement.value,
                    )
                )
            ],
        }

    @staticmethod
    def _normalized_projection(projection: dict[str, object]) -> dict[str, object]:
        def ordered(values: list[object] | None, key):
            return sorted(values or [], key=key)

        return {
            "locations": sorted(_projection_values(projection, "locations") or []),
            "industry_ids": sorted(_projection_values(projection, "industry_ids") or []),
            "skills": ordered(
                _projection_values(projection, "skills"),
                lambda value: str(value["skill_id"]),
            ),
            "education": ordered(
                _projection_values(projection, "education"),
                lambda value: (
                    value["degree_level"],
                    value["target_grad_start"] or "",
                    value["target_grad_end"] or "",
                ),
            ),
            "eligibility": ordered(
                _projection_values(projection, "eligibility"),
                lambda value: (
                    value["requirement_type"],
                    value["value"],
                ),
            ),
        }

    @staticmethod
    def _replace_requirements(
        job_id,
        session,
        *,
        locations: list[object],
        industry_ids: list[object],
        skills: list[object],
        education: list[object],
        eligibility: list[object],
    ) -> None:
        session.execute(delete(JobIndustry).where(JobIndustry.job_id == job_id))
        session.execute(delete(JobLocation).where(JobLocation.job_id == job_id))
        session.execute(delete(JobSkillRequirement).where(JobSkillRequirement.job_id == job_id))
        session.execute(
            delete(JobEducationRequirement).where(JobEducationRequirement.job_id == job_id)
        )
        session.execute(
            delete(JobEligibilityRequirement).where(JobEligibilityRequirement.job_id == job_id)
        )
        session.add_all(
            JobIndustry(job_id=job_id, industry_id=UUID(str(industry_id)))
            for industry_id in industry_ids
        )
        session.add_all(
            JobLocation(
                job_id=job_id,
                location_raw=str(location),
                location_id=resolve_location(session, str(location)),
            )
            for location in locations
        )
        session.add_all(
            JobSkillRequirement(
                job_id=job_id,
                skill_id=UUID(str(skill["skill_id"])),
                importance=skill["importance"],
                description=skill["description"],
            )
            for skill in skills
        )
        session.add_all(
            JobEducationRequirement(
                job_id=job_id,
                degree_level=education_item["degree_level"],
                target_grad_start=CanonicalJobService._date(education_item["target_grad_start"]),
                target_grad_end=CanonicalJobService._date(education_item["target_grad_end"]),
            )
            for education_item in education
        )
        session.add_all(
            JobEligibilityRequirement(
                job_id=job_id,
                requirement_type=eligibility_item["requirement_type"],
                value=eligibility_item["value"],
                description=eligibility_item["description"],
            )
            for eligibility_item in eligibility
        )

    @staticmethod
    def _set_lifecycle(
        canonical_job: NormalizedJob,
        lifecycle: str,
        now: datetime,
    ) -> None:
        if canonical_job.lifecycle != lifecycle:
            canonical_job.canonical_updated_at = now
        canonical_job.lifecycle = lifecycle
        canonical_job.is_active = lifecycle != JobLifecycle.CLOSED
        canonical_job.closed_at = now if lifecycle == JobLifecycle.CLOSED else None

    @staticmethod
    def _date(value: object) -> date | None:
        return date.fromisoformat(value) if isinstance(value, str) else None


__all__ = [
    "CanonicalJobService",
    "CanonicalJobUpsert",
    "canonical_url_fingerprint",
    "company_title_location_fingerprint",
    "normalize_source_authority",
]


def adapter_is_secondary(key):
    return key in {"linkedin", "indeed", "intern_insider"}


def supplemental_metadata(observations):
    """Resolve explicit supplemental values with source-level provenance."""
    result = {}
    for observation in sorted(observations, key=_ranking_key):
        metadata = (observation.fact_projection or {}).get("metadata", {})
        for field, value in metadata.items():
            if value and field not in result:
                result[field] = {"value": value, "observation_id": str(observation.id)}
    return result
