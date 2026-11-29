"""Bounded source expansion on the existing collector, with short transactions."""

import hashlib
import json
import logging
import math
import re
from datetime import timedelta

import httpx
from sqlalchemy import case, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert

from backend.app.core.unit_of_work import UnitOfWork
from backend.app.ingestion.live import (
    LiveJobSourceConfig,
    LiveSourceFetchError,
    _retry_after_seconds,
    create_live_adapter,
)
from backend.app.ingestion.public_http import public_get, public_url
from backend.app.ingestion.robots_policy import SourcePermissionError
from backend.app.ingestion.source_detection import detect_source, source_identity
from backend.app.ingestion.source_ownership import assess_ownership, registrable_domain
from backend.app.ingestion.source_permissions import source_restriction
from backend.app.ingestion.unsupported_portals import find_unsupported_portal
from backend.app.models.base import utc_now
from backend.app.models.intelligence import SourceDiscoveryWork, SourceFetchEvidence, SourceRegistry

logger = logging.getLogger("studentsuccessful.discovery")


def effective_sources(seeds, uow_factory=UnitOfWork, *, include_discovered=True):
    """Configured identities win, including disabled seeds; persisted discoveries survive restarts."""
    by_identity = {}
    with uow_factory() as uow:
        uow.session.execute(text("SELECT pg_advisory_xact_lock(260001)"))
        for config in seeds:
            identity = (config.family, source_identity(config))
            by_identity.setdefault(identity, config)
            existing = uow.session.scalar(
                select(SourceRegistry).where(
                    SourceRegistry.provider == config.family, SourceRegistry.identity == identity[1]
                )
            )
            if existing:
                # Never reactivate a discovered alias when a seed is disabled/removed.
                existing.configuration = config.model_dump(mode="json")
                existing.origin = "CONFIGURED"
                existing.ownership_status = "OPERATOR_CONFIGURED"
                existing.enabled = config.enabled
            else:
                owner = uow.session.get(SourceRegistry, config.key)
                if owner and (owner.provider, owner.identity) != identity:
                    raise ValueError("Source key cannot be reassigned to a different board")
                uow.session.execute(
                    insert(SourceRegistry)
                    .values(
                        source_key=config.key,
                        provider=config.family,
                        identity=identity[1],
                        configuration=config.model_dump(mode="json"),
                        origin="CONFIGURED",
                        ownership_status="OPERATOR_CONFIGURED",
                        enabled=config.enabled,
                    )
                    .on_conflict_do_nothing()
                )
        if include_discovered:
            # Fetch registry configs in bounded pages; don't truncate the
            # lifetime discovery inventory to the first 1,000 employers.
            # Runtime network polling remains bounded by the worker lease
            # and max_concurrency, independently of registry size.
            next_key = ""
            seed_keys = {seed.key for seed in seeds}
            while True:
                rows = uow.session.scalars(
                    select(SourceRegistry)
                    .where(SourceRegistry.source_key > next_key)
                    .order_by(SourceRegistry.source_key)
                    .limit(200)
                ).all()
                if not rows:
                    break
                for row in rows:
                    config = LiveJobSourceConfig.model_validate(row.configuration).model_copy(
                        update={"enabled": row.enabled}
                    )
                    if config.key not in seed_keys:
                        by_identity.setdefault((row.provider, row.identity), config)
                next_key = rows[-1].source_key
        uow.commit()
    return tuple(by_identity.values())


def enqueue_urls(records, parent_source, uow_factory=UnitOfWork):
    from backend.app.ingestion.job_scope import scoped_records

    records = scoped_records(records)
    if not records:
        return
    with uow_factory() as uow:
        uow.session.execute(text("SELECT pg_advisory_xact_lock(260002)"))
        # Bound historical suppression while allowing the network to expand after restart.
        uow.session.execute(
            delete(SourceDiscoveryWork).where(
                SourceDiscoveryWork.state != "PENDING",
                SourceDiscoveryWork.due_at < utc_now() - timedelta(days=30),
            )
        )
        available = max(
            0, 5000 - uow.session.scalar(select(func.count()).select_from(SourceDiscoveryWork))
        )
        for record in records:
            for url in (record.application_url, record.source_url):
                if available == 0:
                    break
                try:
                    public_url(url)
                    # Query-bearing unknown URLs may carry access tokens. Never queue them.
                    from urllib.parse import urlsplit

                    if urlsplit(url).query:
                        continue
                except ValueError:
                    continue
                key = hashlib.sha256(url.encode()).hexdigest()
                result = uow.session.execute(
                    insert(SourceDiscoveryWork)
                    .values(
                        url_hash=key, url=url, company=record.company, parent_source=parent_source
                    )
                    .on_conflict_do_nothing()
                )
                available -= result.rowcount
        uow.commit()


def enqueue_career_leads(urls, company, parent_source, uow_factory=UnitOfWork, *, trusted_origin=True):
    """Persist bounded ATS link leads in the existing source-discovery queue.

    Leads are NOT verified jobs, do not enter the public catalog, and require
    the existing adapter verification path before registry insertion.
    """
    if not urls:
        return 0
    inserted = 0
    with uow_factory() as uow:
        uow.session.execute(text("SELECT pg_advisory_xact_lock(260002)"))
        available = max(
            0, 5000 - uow.session.scalar(select(func.count()).select_from(SourceDiscoveryWork))
        )
        for url in urls[:12]:
            if not available:
                break
            try:
                public_url(url)
                from urllib.parse import urlsplit

                if urlsplit(url).query or detect_source(url, company) is None:
                    continue
            except ValueError:
                continue
            result = uow.session.execute(
                insert(SourceDiscoveryWork)
                .values(
                    url_hash=hashlib.sha256(url.encode()).hexdigest(),
                    url=url,
                    company=company,
                    # An HTML anchor is a *lead*, not verified employer ownership.
                    # Mark it for review; never auto-enable a board from untrusted markup.
                    parent_source=(f"ATS_LINK:{parent_source[:41]}" if trusted_origin
                                   else f"ATS_UNTRUSTED:{parent_source[:36]}"),
                )
                .on_conflict_do_nothing()
            )
            inserted += result.rowcount
            available -= result.rowcount
        uow.commit()
    return inserted


def enqueue_employer_leads(leads, parent_source, uow_factory=UnitOfWork):
    """Stage public directory/company links in existing durable discovery work.

    A staged lead is NOT an employer ownership attestation, verified job or
    approved collector. No arbitrary directory discovery ever enables sources.
    """
    if not leads:
        return 0
    inserted = 0
    with uow_factory() as uow:
        uow.session.execute(text("SELECT pg_advisory_xact_lock(260002)"))
        available = max(
            0, 5000 - uow.session.scalar(select(func.count()).select_from(SourceDiscoveryWork))
        )
        candidate_keys = {hashlib.sha256(lead.url.encode()).hexdigest() for lead in leads[:100]}
        existing_keys = set(uow.session.scalars(
            select(SourceDiscoveryWork.url_hash).where(SourceDiscoveryWork.url_hash.in_(candidate_keys))
        ))
        directory_parent = None
        if any(lead.stage == "DIRECTORY_PAGE" for lead in leads[:100]):
            directory_parent = uow.session.get(SourceDiscoveryWork, parent_source)
        for lead in leads[:100]:
            try:
                public_url(lead.url)
                from urllib.parse import urlsplit
                if urlsplit(lead.url).scheme != "https":
                    continue
                if lead.stage == "DIRECTORY_PAGE":
                    from backend.app.ingestion.employer_directory import valid_directory_next_url

                    if (directory_parent is None
                            or directory_parent.parent_source.partition(":")[0]
                            not in {"DIRECTORY", "DIRECTORY_PAGE"}
                            or directory_parent.company != lead.company
                            or not valid_directory_next_url(directory_parent.url, lead.url)):
                        continue
                elif urlsplit(lead.url).query or lead.stage not in {
                    "FRONTIER", "CAREER", "CAREER_LISTING", "DIRECTORY_PROFILE",
                }:
                    continue
            except (ValueError, UnicodeError):
                continue
            clock = utc_now()
            key = hashlib.sha256(lead.url.encode()).hexdigest()
            refresh = {"state": "PENDING", "attempts": 0, "due_at": clock}
            stale = (
                (SourceDiscoveryWork.state != "PENDING")
                & (func.coalesce(SourceDiscoveryWork.checked_at, SourceDiscoveryWork.due_at)
                   < clock - timedelta(days=7))
                & (SourceDiscoveryWork.company == lead.company[:150])
            )
            if available:
                statement = insert(SourceDiscoveryWork).values(
                    url_hash=key, url=lead.url, company=lead.company[:150],
                    parent_source=f"{lead.stage}:{parent_source[:30]}",
                ).on_conflict_do_update(index_elements=["url_hash"], set_=refresh, where=stale)
                result = uow.session.execute(statement)
                if result.rowcount and key not in existing_keys:
                    available -= 1
                    existing_keys.add(key)
            else:
                # A full frontier prevents NEW rows, not weekly refresh of a
                # completed row. No extra capacity or history reset is needed.
                result = uow.session.execute(
                    update(SourceDiscoveryWork).where(SourceDiscoveryWork.url_hash == key, stale)
                    .values(**refresh)
                )
            inserted += result.rowcount
        uow.commit()
    return inserted


def enqueue_directory_urls(entries, uow_factory=UnitOfWork):
    """Explicit operator-approved public directories; idempotent queue seeds."""
    inserted = 0
    with uow_factory() as uow:
        uow.session.execute(text("SELECT pg_advisory_xact_lock(260002)"))
        available = max(
            0, 5000 - uow.session.scalar(select(func.count()).select_from(SourceDiscoveryWork))
        )
        # Seeding is bounded by durable queue capacity, not a silent ten-root
        # slice that would permanently omit later Canadian regions.
        for entry in entries:
            if available <= 0:
                break
            url, name = entry["url"], entry["key"]
            public_url(url)
            from urllib.parse import urlsplit
            if urlsplit(url).scheme != "https" or urlsplit(url).query:
                raise ValueError("Directory source URL must be uncredentialed HTTPS without query")
            if not name or len(name) > 30 or not name.replace("-", "").replace("_", "").isalnum():
                raise ValueError("Directory source key is invalid")
            result = uow.session.execute(
                insert(SourceDiscoveryWork).values(
                    url_hash=hashlib.sha256(url.encode()).hexdigest(),
                    url=url,
                    company=f"Directory {name}",
                    parent_source=f"DIRECTORY:{name}",
                ).on_conflict_do_nothing()
            )
            inserted += result.rowcount
            available -= result.rowcount
        uow.commit()
    return inserted


def process_discovery(
    *,
    uow_factory=UnitOfWork,
    now=utc_now,
    fetch=public_get,
    adapter_factory=create_live_adapter,
    limit=3,
):
    """Lease at most three URLs per cycle, verify outside transactions, register idempotently."""
    outcomes = []
    for claim_index in range(min(limit, 3)):
        clock = now()
        with uow_factory() as uow:
            # A crashed final directory attempt must not permanently disable
            # the operator-approved recurring seed.
            uow.session.execute(
                update(SourceDiscoveryWork)
                .where(
                    SourceDiscoveryWork.state == "PENDING",
                    SourceDiscoveryWork.parent_source.like("DIRECTORY:%"),
                    SourceDiscoveryWork.attempts == 3,
                    SourceDiscoveryWork.due_at <= clock,
                )
                .values(state="PENDING", attempts=0, due_at=clock + timedelta(days=7))
            )
            uow.session.execute(
                update(SourceDiscoveryWork)
                .where(
                    SourceDiscoveryWork.state == "PENDING",
                    SourceDiscoveryWork.attempts == 3,
                    SourceDiscoveryWork.due_at <= clock,
                )
                .values(state="FAILED")
            )
            # Reserve one oldest-first claim per cycle for fairness. The other
            # two advance already identified ATS/career links rather than
            # spending every bounded run on an earlier directory's profiles.
            priority = case(
                (SourceDiscoveryWork.parent_source.like("ATS_LINK:%"), 0),
                (SourceDiscoveryWork.parent_source.like("CAREER:%"), 1),
                (SourceDiscoveryWork.parent_source.like("CAREER_LISTING:%"), 1),
                (SourceDiscoveryWork.parent_source.like("FRONTIER:%"), 2),
                (SourceDiscoveryWork.parent_source.like("DIRECTORY:%"), 3),
                (SourceDiscoveryWork.parent_source.like("DIRECTORY_PAGE:%"), 3),
                else_=4,
            )
            ordering = [SourceDiscoveryWork.due_at, SourceDiscoveryWork.url_hash]
            if claim_index:
                ordering.insert(0, priority)
            work = uow.session.scalar(
                select(SourceDiscoveryWork)
                .where(
                    SourceDiscoveryWork.state == "PENDING",
                    SourceDiscoveryWork.attempts < 3,
                    SourceDiscoveryWork.due_at <= clock,
                )
                .order_by(*ordering)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if work is None:
                uow.commit()
                break
            url, company, key = work.url, work.company, work.url_hash
            stage, _, parent_ref = work.parent_source.partition(":")
            work.attempts += 1
            attempt = work.attempts
            work.due_at = clock + timedelta(minutes=10)
            uow.commit()
        config = None
        status = "UNKNOWN"
        directory_fetched = False
        retry_after_seconds = None
        permission_failure = None
        linked_from = final_url = unsupported = None
        try:
            directory_stage = stage in {"DIRECTORY", "DIRECTORY_PAGE", "DIRECTORY_PROFILE"}
            config = None if directory_stage else detect_source(url, company)
            restriction = source_restriction(url)
            if restriction:
                unsupported = {**restriction, "provider": config.family if config else "permission_restricted"}
                status = "UNSUPPORTED"
            if config is not None and stage == "ATS_LINK":
                # The board link's evidence is the employer page it was found on.
                linked_from = _parent_page(work_parent=parent_ref, uow_factory=uow_factory)
            if config is None and not restriction:
                response = fetch(url, timeout=5)
                if response.status_code == 429 or response.status_code >= 500:
                    retry_after_seconds = _retry_after_seconds(
                        response.headers.get("Retry-After")
                    )
                    raise ValueError("Temporary discovery failure")
                if response.status_code == 200:
                    from backend.app.ingestion.career_links import extract_official_ats_leads
                    from backend.app.ingestion.employer_directory import (
                        EmployerLead,
                        extract_company_careers,
                        extract_directory_leads,
                        extract_directory_next_pages,
                    )
                    from backend.app.ingestion.source_detection import detect_content

                    html = "html" in response.headers.get("content-type", "text/html").lower()
                    if directory_stage:
                        leads = extract_directory_leads(
                            str(response.url), response.text,
                            profile_company=company if stage == "DIRECTORY_PROFILE" else None,
                        ) if html else ()
                        enqueue_employer_leads(leads, key, uow_factory)
                        if html and stage in {"DIRECTORY", "DIRECTORY_PAGE"}:
                            from urllib.parse import urlsplit

                            # Approval belongs to the exact directory origin;
                            # a redirect cannot authorize a new site's frontier.
                            if urlsplit(url).netloc.casefold() == urlsplit(str(response.url)).netloc.casefold():
                                pages = extract_directory_next_pages(str(response.url), response.text)
                                if pages:
                                    enqueue_employer_leads(
                                        tuple(EmployerLead(company, page, "DIRECTORY_PAGE") for page in pages), key, uow_factory,
                                    )
                        directory_fetched = True
                    else:
                        config = detect_content(str(response.url), company, response.text)
                        linked_from, final_url = url, str(response.url)
                        if config is None:
                            unsupported = find_unsupported_portal(
                                str(response.url), response.text if html else None
                            )
                        if html:
                            leads = extract_official_ats_leads(
                                str(response.url), response.text, company
                            )
                            from urllib.parse import urlsplit

                            same_origin = registrable_domain(urlsplit(url).hostname) == registrable_domain(
                                urlsplit(str(response.url)).hostname
                            )
                            # The later ATS handoff only retains a parent hash.
                            # Never let it forget a cross-domain redirect and
                            # reclassify that original page as ownership proof.
                            enqueue_career_leads(leads, company, key, uow_factory,
                                                 trusted_origin=same_origin)
                            if stage in {"CAREER", "CAREER_LISTING"} and config is None and not leads and not unsupported:
                                from dataclasses import replace

                                career_hops = (
                                    tuple(
                                        replace(hop, stage="CAREER_LISTING")
                                        for hop in extract_company_careers(
                                            str(response.url), response.text, company, limit=2
                                        )
                                    )
                                    if stage == "CAREER"
                                    else ()
                                )
                                if career_hops:
                                    enqueue_employer_leads(career_hops, key, uow_factory)
                                else:
                                    unsupported = {
                                        "provider": "unidentified_career_page",
                                        "official_url": str(response.url).split("?", 1)[0].split("#", 1)[0],
                                        "reason": "No recognized public ATS link or structured job feed in bounded career HTML",
                                        "missing_capability": "PUBLISHED_SOURCE_EVIDENCE",
                                        "suggested_method": "Review employer's documented feed or authorized export; do not invent an integration",
                                    }
                            if stage == "FRONTIER":
                                career_hops = extract_company_careers(
                                    str(response.url), response.text, company
                                )
                                enqueue_employer_leads(career_hops, key, uow_factory)
            if config and not restriction:
                with uow_factory() as uow:
                    known = uow.session.scalar(
                        select(SourceRegistry.source_key).where(
                            SourceRegistry.provider == config.family,
                            SourceRegistry.identity == source_identity(config),
                        )
                    )
                if known:
                    status = "VERIFIED"
                else:
                    result = adapter_factory(
                        config.model_copy(update={"max_postings": 2}), timeout_seconds=5
                    ).fetch_with_metadata()
                    if result.skipped_records or result.not_modified:
                        raise ValueError("Source could not be verified")
                    status = "VERIFIED"
        except (LiveSourceFetchError, SourcePermissionError, ValueError) as exc:
            retry = getattr(exc, "retry_after_seconds", None)
            if isinstance(retry, (int, float)) and math.isfinite(retry):
                retry_after_seconds = min(86400, max(0, math.ceil(retry)))
            reason = getattr(exc, "source_permission_reason", None) or getattr(exc, "reason", None)
            if reason is None and str(exc).startswith("SOURCE_"):
                reason = str(exc)
            if not isinstance(reason, str) or not re.fullmatch(r"SOURCE_[A-Z0-9_]{1,80}", reason):
                reason = None
            blocked = reason in {"SOURCE_BLOCKED_ROBOTS", "SOURCE_BLOCKED_TERMS"}
            if reason is not None:
                from urllib.parse import urlsplit

                parts = urlsplit(url)
                permission_failure = {
                    "provider": config.family if config else "permission_restricted",
                    "permission_status": (reason.removeprefix("SOURCE_") if blocked else "POLICY_UNAVAILABLE"),
                    "official_url": parts._replace(query="", fragment="").geturl(),
                    "reason": reason,
                    "http_status": getattr(exc, "status_code", None),
                    "retry_after_seconds": retry_after_seconds,
                    "missing_capability": "SOURCE_PERMISSION",
                    "suggested_method": ("Obtain applicable source permission before collection" if blocked
                                         else "Retry the source policy after backoff; unavailable policy is not permission"),
                }
            status = "UNSUPPORTED" if blocked else ("FAILED" if attempt == 3 else "PENDING")
        except Exception:
            status = "FAILED" if attempt == 3 else "PENDING"
        with uow_factory() as uow:
            work = uow.session.get(SourceDiscoveryWork, key, with_for_update=True)
            if work.attempts != attempt:
                continue
            if permission_failure is not None:
                # The same JSON diagnostic remains inspectable during retries;
                # only a genuine prohibition is a durable UNSUPPORTED gap.
                work.unsupported = {**permission_failure, "company": company}
            elif status == "VERIFIED" or directory_fetched:
                work.unsupported = None
            work.checked_at = clock
            if status == "VERIFIED" and config is not None:
                uow.session.execute(text("SELECT pg_advisory_xact_lock(260001)"))
                existing = uow.session.scalar(
                    select(SourceRegistry).where(
                        SourceRegistry.provider == config.family,
                        SourceRegistry.identity == source_identity(config),
                    )
                )
                ownership = assess_ownership(
                    company=company, config=config, linked_from=linked_from, final_url=final_url,
                    existing_company=(existing.configuration or {}).get("company") if existing else None,
                )
                # A per-source three-attempt lease and bounded discovery
                # queue control collection cost; an arbitrary total-source
                # limit would permanently stop Canada-wide expansion.
                statement = insert(SourceRegistry).values(
                    source_key=config.key,
                    provider=config.family,
                    identity=source_identity(config),
                    configuration=config.model_dump(mode="json"),
                    origin="DISCOVERED",
                    # Link extraction alone cannot independently certify
                    # company ownership, even when an ATS responds successfully.
                    enabled=False,
                    discovered_from=url,
                    ownership_status=ownership.status,
                    ownership_evidence=ownership.to_json(),
                    ownership_checked_at=clock,
                )
                uow.session.execute(statement.on_conflict_do_nothing())
                row = uow.session.scalar(
                    select(SourceRegistry).where(
                        SourceRegistry.provider == config.family,
                        SourceRegistry.identity == source_identity(config),
                    )
                )
                work.result_source = row.source_key if row else None
            if stage == "DIRECTORY" and (directory_fetched or status == "FAILED"):
                # Revisit authorized public directories weekly; no busy re-scan.
                work.state = "PENDING"
                work.attempts = 0
                work.due_at = now() + timedelta(days=7)
            else:
                if unsupported and status in {"UNKNOWN", "UNSUPPORTED"}:
                    # Explicit gap record instead of a silent drop; no retry loop.
                    status = "UNSUPPORTED"
                    work.unsupported = {**unsupported, "company": company}
                work.checked_at = clock
                work.state = status
                work.due_at = now() + timedelta(
                    seconds=max(300 * 2**attempt, retry_after_seconds or 0)
                )
            uow.commit()
        outcomes.append(status)
    return outcomes


def _parent_page(*, work_parent, uow_factory):
    """URL of the discovery page that linked a board, by its stored hash prefix."""
    if not work_parent or not re.fullmatch(r"[0-9a-f]{8,64}", work_parent):
        return None
    with uow_factory() as uow:
        return uow.session.scalar(
            select(SourceDiscoveryWork.url)
            .where(SourceDiscoveryWork.url_hash.like(work_parent + "%"))
            .order_by(SourceDiscoveryWork.url_hash)
            .limit(1)
        )


def preserve_fetch(adapter, uow_factory=UnitOfWork):
    from backend.app.core.config import settings

    pages = getattr(adapter, "evidence_pages", [])
    if not pages or getattr(adapter, "evidence_truncated", False):
        return None
    encoded = json.dumps(pages, sort_keys=True, separators=(",", ":"))
    encoded_bytes = len(encoded.encode())
    max_bytes = getattr(settings, "LIVE_FETCH_EVIDENCE_MAX_BYTES", 32 * 1024 * 1024)
    retention_days = getattr(settings, "LIVE_FETCH_EVIDENCE_RETENTION_DAYS", 7)
    per_source = getattr(settings, "LIVE_FETCH_EVIDENCE_PER_SOURCE", 2)
    if encoded_bytes > min(10 * 1024 * 1024, max_bytes):
        logger.warning("fetch_evidence_budget_exceeded")
        return None
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    clock = utc_now()
    with uow_factory() as uow:
        # Serialize the shared byte budget, not just one employer's local cap.
        # This transaction never covers provider HTTP or body parsing.
        uow.session.execute(text("SELECT pg_advisory_xact_lock(260026)"))
        uow.session.execute(delete(SourceFetchEvidence).where(
            SourceFetchEvidence.last_fetched_at < clock - timedelta(days=retention_days)))
        statement = insert(SourceFetchEvidence).values(
            source_key=adapter.key,
            content_hash=digest,
            parser_version=getattr(adapter, "evidence_parser_version", "structured-v2"),
            configuration=adapter.config.model_dump(mode="json"),
            pages=pages,
            byte_size=encoded_bytes,
            last_fetched_at=clock,
        )
        uow.session.execute(
            statement.on_conflict_do_update(
                index_elements=["source_key", "content_hash"],
                set_={"last_fetched_at": clock, "byte_size": encoded_bytes},
            )
        )
        # Per-source retention is independent of canonical observation history.
        old = (
            select(SourceFetchEvidence.content_hash)
            .where(SourceFetchEvidence.source_key == adapter.key)
            .order_by(SourceFetchEvidence.last_fetched_at.desc(), SourceFetchEvidence.content_hash)
            .offset(per_source)
        )
        uow.session.execute(
            delete(SourceFetchEvidence).where(
                SourceFetchEvidence.source_key == adapter.key,
                SourceFetchEvidence.content_hash.in_(old),
            )
        )
        # The migration backfills logical byte_size once. Its compact aggregate
        # avoids loading/serializing every employer's descriptions per fetch.
        charged_size = func.coalesce(SourceFetchEvidence.byte_size, func.pg_column_size(SourceFetchEvidence.pages))
        total = int(uow.session.scalar(select(func.coalesce(func.sum(charged_size), 0))) or 0)
        while total > max_bytes:
            oldest = uow.session.execute(select(
                SourceFetchEvidence.source_key, SourceFetchEvidence.content_hash,
                charged_size.label("charged_bytes"),
            ).order_by(SourceFetchEvidence.last_fetched_at, SourceFetchEvidence.source_key,
                       SourceFetchEvidence.content_hash).limit(200)).all()
            if not oldest:
                break
            for row in oldest:
                if total <= max_bytes:
                    break
                uow.session.execute(delete(SourceFetchEvidence).where(
                    SourceFetchEvidence.source_key == row.source_key,
                    SourceFetchEvidence.content_hash == row.content_hash,
                ))
                total -= int(row.charged_bytes or 0)
        retained = uow.session.scalar(select(SourceFetchEvidence.content_hash).where(
            SourceFetchEvidence.source_key == adapter.key, SourceFetchEvidence.content_hash == digest)) is not None
        uow.commit()
    return digest if retained else None


def replay_fetch(source_key, digest, uow_factory=UnitOfWork):
    """Parse stored evidence without network or lifecycle/alert side effects; return DTOs."""
    with uow_factory() as uow:
        row = uow.session.get(SourceFetchEvidence, (source_key, digest))
        if row is None:
            raise ValueError("Unknown fetch evidence")
        config = LiveJobSourceConfig.model_validate(row.configuration)
        pages = list(row.pages)
        parser_version = row.parser_version
    if parser_version == "greenhouse-detail-v1":
        from backend.app.ingestion.live import LiveFetchResult

        if config.family != "greenhouse" or len(pages) != 1:
            raise ValueError("Invalid Greenhouse detail evidence")
        adapter = create_live_adapter(config)
        record = adapter._parse_record(json.loads(pages[0]["content"]))
        return LiveFetchResult((record,), 1, 0, 0, False, 200, None, None, False)

    def handler(request):
        if not pages:
            raise ValueError("Replay is missing a response; network is forbidden")
        page = pages.pop(0)
        if str(request.url) != page["url"]:
            raise ValueError("Replay request differs from captured evidence")
        return httpx.Response(
            page["status"], text=page["content"], headers={"content-type": page["content_type"]}
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return create_live_adapter(config, client=client).fetch_with_metadata()
