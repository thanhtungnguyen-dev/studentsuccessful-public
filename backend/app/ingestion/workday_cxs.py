"""Bounded, opt-in public Workday CXS careers adapter.

Workday CXS is *not* a documented, guaranteed public API. A source must be
explicitly configured and legally authorized for polling. No credentials,
sessions, employee endpoints, applications, or CAPTCHA workflows are used.
Each worker claim reads at most one 20-row list page and 20 job detail pages.
"""

import hashlib
import re
from urllib.parse import unquote, urlsplit

import httpx

from backend.app.ingestion.live import (
    LiveFetchResult,
    LiveSourceAdapter,
    LiveSourceFetchError,
    LiveSourceRecordError,
    _deduplicated_locations,
    _hours_type,
    _html_to_text,
    _required_text,
    _retry_after_seconds,
    _work_mode,
)
from backend.app.ingestion.public_http import public_workday_post_json

# With a search term, only titles that can be a student or graduate posting get a detail
# request: Workday's search is fuzzy and returns unrelated rows.
STUDENT_TITLE = re.compile(
    r"\b(?:intern(?:ship)?s?|co-?op|stagiaire|stage|student|fresher|new[ -]?grad(?:uate)?|graduate|"
    r"entry[ -]level|junior|early[ -]career|campus|summer|winter|fall|2027|2028)\b", re.IGNORECASE)


def workday_locations(info):
    """Preserve each official location without copying a primary country."""
    country = info.get("country")
    country_name = country.get("descriptor") if isinstance(country, dict) else None
    if country_name is not None and not isinstance(country_name, str):
        raise LiveSourceRecordError("Workday country is malformed")
    locations = []
    primary = info.get("location")
    if isinstance(primary, str) and primary.strip():
        primary = primary.strip()
        if country_name and country_name.casefold() not in primary.casefold():
            primary += f", {country_name}"
        locations.append(primary)
    extras = info.get("additionalLocations")
    if isinstance(extras, list):
        for item in extras[:20]:
            label = (
                item if isinstance(item, str)
                else item.get("descriptor") if isinstance(item, dict) else None
            )
            if isinstance(label, str) and label.strip():
                locations.append(label.strip())
    return _deduplicated_locations(locations)


class WorkdayCxsAdapter(LiveSourceAdapter):
    family = "workday"

    def _coordinates(self):
        parsed = urlsplit(self.config.public_board_url)
        host = parsed.hostname
        site = parsed.path.strip("/")
        tenant = host.split(".")[0]
        root = f"https://{host}/wday/cxs/{tenant}/{site}"
        return host, site, root

    def _posting_dto(self, raw, root, host, site):
        if not isinstance(raw, dict):
            raise LiveSourceRecordError("Invalid Workday listing row")
        external_path = raw.get("externalPath")
        if (
            not isinstance(external_path, str)
            or not external_path.startswith("/job/")
            or len(external_path) > 500
            or "//" in external_path or ".." in external_path
            or "?" in external_path or "#" in external_path
            or "\\" in external_path
        ):
            raise LiveSourceRecordError("Workday listing has no safe public vacancy path")
        # Reject encoded traversal/control characters before even constructing
        # a detail request. Vendor paths may contain ordinary URL escapes.
        decoded_path = unquote(external_path)
        if (
            any(part in {".", ".."} for part in decoded_path.split("/"))
            or "//" in decoded_path or "\\" in decoded_path or "%" in decoded_path
            or any(ord(char) < 32 or ord(char) == 127 for char in decoded_path)
        ):
            raise LiveSourceRecordError("Unsafe encoded Workday vacancy path")
        detail = self._get_json(root + external_path, track_response_metadata=False)
        if not isinstance(detail, dict) or not isinstance(detail.get("jobPostingInfo"), dict):
            raise LiveSourceRecordError("Workday detail missing posting data")
        info = detail["jobPostingInfo"]
        if info.get("posted") is False or info.get("canApply") is False:
            return None
        title = _required_text(info, "title")
        req = info.get("jobReqId")
        if req is None or req == "":
            req = external_path.rsplit("/", 1)[-1]
        if type(req) not in {str, int} or not str(req).strip():
            raise LiveSourceRecordError("Workday requisition identity missing")
        description = info.get("jobDescription")
        if description is not None and not isinstance(description, str):
            raise LiveSourceRecordError("Workday description is not text")
        locations = workday_locations(info)
        url = f"https://{host}/{site}{external_path}"
        return self._build_dto(
            external_id=str(req),
            source_url=url,
            application_url=url,
            title=title,
            description=_html_to_text(description) if description else None,
            locations=locations,
            # A 40-hour schedule is not a permanent full-time relationship.
            # Let title evidence establish internship status.
            hours_type=_hours_type(info.get("timeType")),
            work_mode=_work_mode(info.get("remoteType")),
        )

    def fetch_batches(self, *, continuation=None, etag=None, last_modified=None):
        self._reset_http_usage()
        host, site, root = self._coordinates()
        cursor_id = hashlib.sha256(self.config.public_board_url.encode()).hexdigest()[:16]
        prefix = f"wd:{cursor_id}:"
        if continuation is not None and not continuation.startswith(prefix):
            raise LiveSourceFetchError("Foreign Workday continuation", category="INVALID_CURSOR")
        offset_text = continuation[len(prefix):] if continuation is not None else "0"
        if not offset_text.isdecimal() or len(offset_text) > 4:
            raise LiveSourceFetchError("Invalid Workday continuation", category="INVALID_CURSOR")
        offset = int(offset_text)
        if offset > 2000:
            raise LiveSourceFetchError("Invalid Workday offset", category="INVALID_CURSOR")
        # Workday's public listing interface has a 20-row page. Do not expand
        # concurrency or follow suggested facets automatically.
        url = root + "/jobs"
        page_size = min(20, self.config.max_postings)
        search_text = (self.config.search_text or "").strip()
        request = {"appliedFacets": {}, "limit": page_size, "offset": offset, "searchText": search_text}
        try:
            from backend.app.ingestion.source_permissions import assert_source_permitted

            assert_source_permitted(url)
            response = (
                self._client.post(
                    url, json=request, headers={"Accept": "application/json"},
                    timeout=self._timeout_seconds, follow_redirects=False,
                )
                if self._client is not None
                else public_workday_post_json(url, request, timeout=self._timeout_seconds)
            )
        except (httpx.HTTPError, ValueError) as exc:
            raise self._transport_failure(exc, method="POST", url=url,
                message=("Workday public listing timed out" if isinstance(exc, httpx.TimeoutException)
                         else "Workday public listing unavailable")) from exc
        usage = self._record_http_usage(response.extensions.get("ss_http_usage"), method="POST", url=url,
                                        response=response)
        if response.status_code != 200:
            category = "RATE_LIMITED" if response.status_code == 429 else (
                "HTTP_5XX" if response.status_code >= 500 else "HTTP_ERROR"
            )
            failure = LiveSourceFetchError(
                f"Workday listing returned HTTP {response.status_code}",
                category=category, status_code=response.status_code,
                retry_after_seconds=_retry_after_seconds(response.headers.get("Retry-After")),
            )
            failure.ss_http_usage = usage
            raise failure
        if len(response.content) > 5 * 1024 * 1024:
            raise LiveSourceFetchError("Oversized Workday board response", category="OVERSIZED_RESPONSE")
        try:
            data = response.json()
        except (ValueError, UnicodeDecodeError) as exc:
            raise LiveSourceFetchError("Malformed Workday board JSON", category="MALFORMED_RESPONSE") from exc
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("jobPostings"), list)
            or type(data.get("total")) is not int
            or data["total"] < 0
        ):
            raise LiveSourceFetchError("Invalid Workday board page", category="MALFORMED_RESPONSE")
        jobs = data["jobPostings"]
        total = data["total"]
        if (
            len(jobs) > page_size
            or (total > offset and not jobs)
            or (offset == 0 and total < len(jobs))
        ):
            raise LiveSourceFetchError("Incomplete Workday board page", category="PARTIAL_RESPONSE")
        self.evidence_pages = []
        self.evidence_truncated = True  # Do not retain unaudited proprietary responses.
        self._last_http_status = response.status_code
        self._last_etag = self._last_modified = None
        self._evidence_bytes = len(response.content)
        output = []
        skipped = 0
        for raw in jobs:
            if search_text and not (isinstance(raw, dict) and STUDENT_TITLE.search(str(raw.get("title") or ""))):
                continue  # not a student/graduate title: no detail request
            try:
                dto = self._posting_dto(raw, root, host, site)
                if dto is not None:
                    output.append(dto)
            except LiveSourceRecordError:
                skipped += 1
        next_offset = offset + len(jobs)
        # A search result is never the whole board: it must not close postings it did not list.
        full_board = offset == 0 and next_offset == total and skipped == 0 and not search_text
        # Some public CXS tenants report total=0 on continuation pages. A
        # full page there is not the end of the board. Never infer closure
        # from a multi-page scan or from the provider's result ceiling.
        end_of_listing = next_offset >= total if total > 0 else len(jobs) < page_size
        if end_of_listing or next_offset >= 2000:
            next_offset = 0
        yield LiveFetchResult(
            records=tuple(output),
            fetched_records=len(jobs),
            skipped_records=skipped,
            filtered_records=len(jobs) - len(output) - skipped,
            not_modified=False,
            http_status=response.status_code,
            etag=None,
            last_modified=None,
            complete_listing=full_board,
            continuation=prefix + str(next_offset),
        )

    def fetch_with_metadata(self, *, etag=None, last_modified=None):
        return next(self.fetch_batches(etag=etag, last_modified=last_modified))
