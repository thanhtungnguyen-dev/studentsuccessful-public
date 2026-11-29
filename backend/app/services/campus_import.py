"""Private, user-authorized UCalgary Elevate export intake.

This module never contacts Elevate, handles credentials, or publishes to the
global canonical job feed. All rows belong to the submitting student and are
stored in the existing owner-scoped discovery-candidate tables.
"""

import csv
import hashlib
import io
import json
import math
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit
from uuid import uuid4

from sqlalchemy import func, select

from backend.app.core.exceptions import StudentSuccessfulException
from backend.app.domain.contracts import content_hash
from backend.app.ingestion.public_http import public_url
from backend.app.models.job import JobLifecycle, NormalizedJob, published_eligible
from backend.app.models.platform import DiscoveryBatch, DiscoveryCandidate
from backend.app.models.taxonomy import Company
from backend.app.models.user import User
from backend.app.schemas.platform import CandidateBatchRead

PORTAL = "UCALGARY_ELEVATE"
PORTAL_URL = (
    "https://elevate.ucalgary.ca/myAccount/science/"
    "scienceCo-opInternship/SCIOverview/postings.htm"
)
MAX_ROWS = 100

_COLUMNS = {
    "portal_id": {"postingid", "portalid", "jobid", "id", "postingnumber", "jobnumber"},
    "title": {"title", "jobtitle", "position", "positiontitle", "jobname"},
    "company": {"company", "companyname", "employer", "organization", "organizationname"},
    "location": {"location", "city", "joblocation", "worklocation"},
    "term": {"term", "workterm", "semester", "session", "startterm"},
    "deadline": {"deadline", "appdeadline", "applicationdeadline", "closingdate", "applyby", "dateclosed", "closing"},
    "description": {"description", "jobdescription", "positiondescription"},
    "qualifications": {"qualifications", "requirements", "jobrequirements"},
    "application_instructions": {"applicationinstructions", "howtoapply", "applyinstructions"},
    "application_url": {"applicationurl", "applylink", "applyurl", "postingurl"},
    "duration": {"duration", "termduration", "workduration", "durationweeks", "durationmonths"},
    "deadline_timezone": {"deadlinetimezone", "timezone", "closingtimezone", "applytimezone"},
    "eligibility": {"eligibility", "studenteligibility", "qualificationsrequired", "whoiseligible"},
    "observed_at": {"lastobserved", "lastobservedat", "dateobserved", "exportedat"},
}


def _problem(message: str):
    raise StudentSuccessfulException(422, "INVALID_CAMPUS_EXPORT", message)


def _header(value: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def _text(value: object, limit: int) -> str:
    if value is None:
        return ""
    if type(value) not in {str, int, float}:
        _problem("Campus field must be text or a number")
    if isinstance(value, float) and not math.isfinite(value):
        _problem("Campus numeric fields must be finite")
    text_value = str(value)
    if any(ord(char) < 32 and char not in "\n\r\t" for char in text_value):
        _problem("Campus fields contain unsupported control characters")
    # Reject truncation: in particular, two long IDs must not become one posting.
    # Text is untrusted and must be rendered as text by clients.
    cleaned = " ".join(text_value.split())
    if len(cleaned) > limit:
        _problem("Campus field exceeds its supported length")
    return cleaned


class _HtmlTables(HTMLParser):
    """Parse user-saved tables only; scripts, links and forms are never executed."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.in_row = False
        self.in_cell = False
        self.in_hidden = 0
        self.buffer = []
        self.row = []
        self.tables = []
        self.table = []

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.depth += 1
            if self.depth == 1:
                self.table = []
        elif tag in {"script", "style"}:
            self.in_hidden += 1
        elif self.depth == 1 and tag == "tr":
            self.in_row = True
            self.row = []
        elif self.depth == 1 and self.in_row and tag in {"th", "td"}:
            self.in_cell = True
            self.buffer = []

    def handle_data(self, data):
        if self.in_cell and not self.in_hidden:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.in_hidden = max(0, self.in_hidden - 1)
        elif self.depth == 1 and self.in_cell and tag in {"th", "td"}:
            self.row.append(" ".join("".join(self.buffer).split()))
            self.buffer = []
            self.in_cell = False
        elif self.depth == 1 and self.in_row and tag == "tr":
            if self.row and len(self.table) <= MAX_ROWS + 1:
                self.table.append(self.row)
            self.in_row = False
        elif tag == "table" and self.depth:
            if self.depth == 1 and self.table:
                self.tables.append(self.table)
            self.depth -= 1


def _records_from_export(format_name: str, content: str):
    if format_name == "JSON":
        def unique_object(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("Duplicate JSON field")
                result[key] = value
            return result

        def reject_constant(_value):
            raise ValueError("Nonstandard JSON numeric constant")

        try:
            raw = json.loads(
                content.lstrip("\ufeff"),
                object_pairs_hook=unique_object, parse_constant=reject_constant,
            )
        except (ValueError, TypeError, RecursionError):
            _problem("Invalid JSON export")
        if isinstance(raw, dict):
            raw = raw.get("items")
        if not isinstance(raw, list) or not all(isinstance(item, dict) for item in raw):
            _problem("JSON export must contain a list of posting objects")
        return raw

    if format_name == "HTML":
        parser = _HtmlTables()
        parser.feed(content)
        for table in parser.tables:
            if len(table) < 2:
                continue
            headings = {_header(h) for h in table[0]}
            if not any(h in _COLUMNS["portal_id"] for h in headings):
                continue
            if any(len(row) != len(table[0]) for row in table[1:]):
                _problem("Campus table rows must match their headers")
            named_headers = [_header(value) for value in table[0] if _header(value)]
            if len(set(named_headers)) != len(named_headers):
                _problem("Campus export has duplicate column headers")
            return [{key: value for key, value in zip(table[0], row, strict=True) if _header(key)}
                    for row in table[1:]]
        _problem("No supported postings table with a posting ID header was found")

    if format_name in {"CSV", "TSV"}:
        try:
            reader = csv.reader(
                io.StringIO(content.lstrip("\ufeff")),
                delimiter="\t" if format_name == "TSV" else ",",
                strict=True,
            )
            headings = next(reader, None)
            if not headings:
                _problem("Missing export column headers")
            named_headers = [_header(value) for value in headings if _header(value)]
            if len(set(named_headers)) != len(named_headers):
                _problem("Campus export has duplicate column headers")
            rows = []
            for values in reader:
                if not values:
                    continue
                if len(values) != len(headings):
                    _problem("Campus export rows must match their headers")
                # Exported posting tables have unnamed selection/action columns.
                # Ignore only unnamed fields; duplicate named headers still fail.
                rows.append({key: value for key, value in zip(headings, values, strict=True) if _header(key)})
                if len(rows) > MAX_ROWS:
                    _problem("Campus export must contain 1–100 postings")
            return rows
        except csv.Error:
            _problem("Invalid delimited campus export")

    _problem("Unsupported campus export format")


def parse_campus_export(format_name: str, content: str) -> list[dict[str, str]]:
    try:
        if len(content) > 200_000 or len(content.encode("utf-8")) > 256 * 1024:
            _problem("Campus export exceeds its supported size")
    except UnicodeError:
        _problem("Campus export must contain valid Unicode text")
    raw = _records_from_export(format_name, content)
    if not raw or len(raw) > MAX_ROWS:
        _problem("Campus export must contain 1–100 postings")
    result = []
    ids = set()
    for record in raw:
        normalized = {_header(key): value for key, value in record.items()}
        if len(normalized) != len(record):
            _problem("Campus export has duplicate normalized field names")
        values = {}
        for field, aliases in _COLUMNS.items():
            maximum = {
                "portal_id": 100, "title": 200, "company": 150,
                "description": 10000, "qualifications": 6000,
                "application_instructions": 3000,
            }.get(field, 1000)
            matches = {
                _text(normalized[alias], maximum)
                for alias in aliases if alias in normalized
            } - {""}
            if len(matches) > 1:
                _problem("Campus export contains conflicting field aliases")
            values[field] = next(iter(matches), "")
        if not values["portal_id"] or not values["title"] or not values["company"]:
            _problem("Each posting requires portal ID, title, and employer")
        if values["portal_id"] in ids:
            _problem("Duplicate portal ID in the same import")
        ids.add(values["portal_id"])
        # Private portal links can include credentials in query fragments. Never
        # persist those values; they are not needed for student-owned tracking.
        url = values["application_url"]
        if url:
            try:
                parts = urlsplit(public_url(url))
                if parts.scheme != "https" or parts.query or parts.fragment:
                    raise ValueError("Sensitive or unsupported application URL")
            except (ValueError, UnicodeError):
                values["application_url"] = ""
                values["application_link_redacted"] = "YES"
        values["campus_portal"] = PORTAL
        values["privacy"] = "OWNER_ONLY"
        values["verification"] = "CAMPUS_EXPORT_NOT_EMPLOYER_VERIFIED"
        result.append(values)
    return result


def _find_exact_public_job(session, record):
    """Only link campus and public job when an explicit URL, employer and title agree.

    No campus facts are merged into canonical public records. Restricted Elevate
    destinations are intentionally never treated as public job identities.
    """
    url = record.get("application_url")
    if not url or "elevate.ucalgary.ca" in (urlsplit(url).hostname or ""):
        return None
    matches = session.execute(
        select(NormalizedJob.id)
        .join(Company, Company.id == NormalizedJob.company_id)
        .where(
            published_eligible(),
            NormalizedJob.is_active.is_(True),
            NormalizedJob.lifecycle != JobLifecycle.CLOSED,
            NormalizedJob.application_url == url,
            func.lower(NormalizedJob.title) == record["title"].casefold(),
            func.lower(Company.name) == record["company"].casefold(),
        )
        .limit(2)
    ).scalars().all()
    return matches[0] if len(matches) == 1 else None


class CampusImportService:
    @staticmethod
    def ingest(owner, payload, uow):
        rows = parse_campus_export(payload.format, payload.content)
        session = uow.session
        # Lock one owner row to serialize repeated imports and avoid duplicate
        # identities across concurrent submissions from the same student.
        session.scalar(select(User.id).where(User.id == owner).with_for_update())
        digest = content_hash({"portal": PORTAL, "rows": rows})
        previous = session.scalar(
            select(DiscoveryBatch).where(
                DiscoveryBatch.user_id == owner,
                DiscoveryBatch.request_key == payload.request_key,
            )
        )
        if previous is not None:
            if previous.payload_sha256 != digest:
                raise StudentSuccessfulException(
                    409, "DISCOVERY_IDEMPOTENCY_CONFLICT",
                    "Batch key was already used for different content",
                )
            return CandidateBatchRead(id=previous.id, results=previous.results)

        batch = DiscoveryBatch(
            id=uuid4(), user_id=owner, request_key=payload.request_key,
            payload_sha256=digest, actor="USER",
        )
        session.add(batch)
        session.flush()
        outcomes = []
        observed_at = datetime.now(timezone.utc).isoformat()
        for row in rows:
            row["imported_at"] = observed_at
            matched_job_id = _find_exact_public_job(session, row)
            campus_status = "LINKED" if matched_job_id else "REVIEW"
            campus_reason = (
                "CAMPUS_EXACT_PUBLIC_URL_TITLE_EMPLOYER"
                if matched_job_id else "PRIVATE_CAMPUS_POSTING"
            )
            identity = hashlib.sha256(
                f"{PORTAL}:{row['portal_id']}".encode()
            ).hexdigest()
            candidate = session.scalar(
                select(DiscoveryCandidate)
                .where(
                    DiscoveryCandidate.user_id == owner,
                    DiscoveryCandidate.identity_sha256 == identity,
                )
                .with_for_update()
                .limit(1)
            )
            if candidate is None:
                candidate = DiscoveryCandidate(
                    id=uuid4(), user_id=owner, batch_id=batch.id,
                    discovery_id=row["portal_id"], identity_sha256=identity,
                    source_url=PORTAL_URL, application_url=None,
                    title=row["title"], company=row["company"], facts=row,
                    status=campus_status, reason=campus_reason,
                    canonical_job_id=matched_job_id,
                )
                session.add(candidate)
            else:
                candidate.title = row["title"]
                candidate.company = row["company"]
                candidate.facts = row
                candidate.status = campus_status
                candidate.reason = campus_reason
                candidate.canonical_job_id = matched_job_id
            outcomes.append(
                {
                    "discovery_id": row["portal_id"],
                    "candidate_id": str(candidate.id),
                    "status": campus_status,
                    "reason": campus_reason,
                    "canonical_job_id": str(matched_job_id) if matched_job_id else None,
                }
            )
        batch.results = outcomes
        session.flush()
        result = CandidateBatchRead(id=batch.id, results=outcomes)
        uow.commit()
        return result

    @staticmethod
    def list_private(owner, session, *, limit=100, offset=0):
        rows = session.scalars(
            select(DiscoveryCandidate)
            .where(
                DiscoveryCandidate.user_id == owner,
                DiscoveryCandidate.facts["campus_portal"].astext == PORTAL,
            )
            .order_by(DiscoveryCandidate.created_at.desc(), DiscoveryCandidate.id)
            .offset(offset)
            .limit(limit)
        )
        return [
            {
                **row.facts,
                "id": str(row.id), "portal_id": row.discovery_id,
                "title": row.title, "company": row.company,
                "status": row.status, "reason": row.reason,
                "canonical_job_id": (
                    str(row.canonical_job_id) if row.canonical_job_id else None
                ),
            }
            for row in rows
        ]
