"""Offline, bounded extraction of *recognized official ATS boards* from career-page HTML.

This is lead discovery only: a link does not verify a board or an opening.
Unknown and proprietary links remain unsupported until their adapter is reviewed.
Never fetch URLs from this module; callers use the pinned public transport.
"""

import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

from backend.app.ingestion.public_http import public_url
from backend.app.ingestion.source_detection import detect_source, source_identity

MAX_HTML_CHARS = 1536 * 1024
MAX_ANCHORS = 1024
MAX_BOARD_LEADS = 12
GREENHOUSE_EMBED_HOSTS = frozenset({"boards.greenhouse.io", "job-boards.greenhouse.io"})
GREENHOUSE_EMBED_PATHS = frozenset({"/embed/job_board", "/embed/job_board/js"})


class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in {"a", "iframe", "script"} or len(self.hrefs) >= MAX_ANCHORS:
            return
        attribute = "href" if tag == "a" else "src"
        href = next((value for key, value in attrs if key == attribute), None)
        if not isinstance(href, str):
            return
        if tag == "script":
            # Scripts are accepted only for Greenhouse's documented public
            # board embed (``/embed/job_board/js?for=<board>``). Arbitrary
            # third-party scripts are never treated as ATS leads.
            parsed = urlsplit(href.strip())
            if (parsed.scheme != "https"
                    or parsed.hostname not in GREENHOUSE_EMBED_HOSTS
                    or parsed.path != "/embed/job_board/js"):
                return
        self.hrefs.append(href)


def _canonical_board_url(config):
    """Return a non-user-specific board URL with no query or job identifier."""
    family = config.family
    if family == "greenhouse":
        return f"https://job-boards.greenhouse.io/{config.board_token}"
    if family == "lever":
        host = "jobs.eu.lever.co" if config.region == "eu" else "jobs.lever.co"
        return f"https://{host}/{config.site}"
    if family == "ashby":
        return f"https://jobs.ashbyhq.com/{config.job_board}"
    if family == "smartrecruiters":
        return f"https://jobs.smartrecruiters.com/{config.company_identifier}"
    if family in {"workable", "recruitee", "personio", "teamtailor", "workday"}:
        return config.public_board_url
    return None


def extract_official_ats_leads(page_url: str, html: str, company: str, *, limit=MAX_BOARD_LEADS):
    """Recognize ATS links/embeds without traversing arbitrary sites or private queries.

    The returned tuple is deterministic, bounded and deduplicated by ATS identity.
    Provider verification is required before a discovered source is registered.
    """
    public_url(page_url)
    if not 1 <= limit <= MAX_BOARD_LEADS:
        raise ValueError("Invalid lead limit")
    if len(html) > MAX_HTML_CHARS:
        html = html[:MAX_HTML_CHARS]
    collector = _Anchors()
    collector.feed(html)
    results = []
    seen = set()
    for href in collector.hrefs:
        try:
            url = urljoin(page_url, href)
            parsed = urlsplit(url)
            # Secrets in arbitrary URLs must never be persisted as leads.
            if parsed.fragment or parsed.scheme != "https":
                continue
            public_url(url)
            query = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=20)
            greenhouse = parsed.hostname in GREENHOUSE_EMBED_HOSTS
            if greenhouse and parsed.path.startswith("/embed/"):
                # Greenhouse's documented public board iframe and script embed
                # both use for=<board>. Never interpret the literal /embed path
                # as an employer token.
                values = query.get("for", [])
                if (parsed.path not in GREENHOUSE_EMBED_PATHS or set(query) != {"for"}
                        or len(values) != 1 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", values[0])
                        or ".." in values[0]):
                    continue
                url = f"https://job-boards.greenhouse.io/{values[0]}"
            elif parsed.query:
                query_free = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
                detected = detect_source(query_free, company)
                if detected is None:
                    continue
                # Discard only recognized public filters. Do not strip arbitrary
                # query strings, tracking/session keys or credentials from URLs.
                workday_search = detected.family == "workday" and set(query) == {"q"}
                greenhouse_filter = (
                    greenhouse and detected.family == "greenhouse" and query
                    and set(query) <= {"departments[]", "offices[]"}
                    and all(re.fullmatch(r"[0-9]{1,20}", value)
                            for values in query.values() for value in values)
                )
                if not (workday_search or greenhouse_filter):
                    continue
                url = query_free
            config = detect_source(url, company)
            if config is None:
                continue
            board = _canonical_board_url(config)
            if board is None:
                continue
            public_url(board)
            identity = (config.family, source_identity(config))
            if identity not in seen:
                seen.add(identity)
                results.append(board)
                if len(results) >= limit:
                    break
        except (ValueError, UnicodeError):
            continue
    return tuple(results)
