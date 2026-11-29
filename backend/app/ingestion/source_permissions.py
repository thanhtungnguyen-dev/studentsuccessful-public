"""Known source restrictions, applied before collector network access.

Absence here is not approval for recurring collection or redistribution.
These entries document an observed restriction; only a reviewed permission or
applicable exemption should remove one. Public human-facing URLs stay usable.
"""

from posixpath import normpath
from urllib.parse import parse_qs, unquote, urlsplit

_NASDAQ_TERMS = "https://www.nasdaq.com/legal"
_RESTRICTED_HOSTS = (
    "nasdaq.wd1.myworkdayjobs.com", "nasdaq.com", "verafin.com",
)
_TERMS_REVIEW_VERSION = "2026-11-17.1"
# Employer restrictions also apply at the exact board identity on a shared ATS.
# A provider's documented public API does not exempt an employer's own terms.
_REVIEWED_EMPLOYER_RESTRICTIONS = (
    {
        "company": "DoorDash", "hosts": ("doordash.com", "careersatdoordash.com"),
        "boards": (("greenhouse", "doordash"), ("greenhouse", "doordashusa"), ("greenhouse", "doordashcanada")),
        "policy_url": "https://help.doordash.com/en-us/legal/article/cx-terms-and-conditions",
        "reason": "Careers-linked terms section 5(p-r) prohibit automated collection/scraping without written permission; no applicable career-feed exemption is recorded",
    },
    {
        "company": "Databricks", "hosts": ("databricks.com",), "boards": (("greenhouse", "databricks"),),
        "policy_url": "https://www.databricks.com/legal/terms-of-use",
        "reason": "Website terms section 4 restrict automated extraction, systematic databases and third-party applications without consent; no applicable career-feed exemption is recorded",
    },
    {
        "company": "Cohere", "hosts": ("cohere.com", "cohere.ai"), "boards": (("ashby", "cohere"),),
        "policy_url": "https://cohere.com/terms-of-use",
        "reason": "Terms section 14(10,17,19) restrict automated extraction, distribution and significant copying; no applicable career-feed exemption is recorded",
    },
    {
        "company": "HeyGen", "hosts": ("heygen.com",), "boards": (("greenhouse", "heygen"),),
        "policy_url": "https://www.heygen.com/terms",
        "reason": "Terms section 2 restrict crawler/data extraction; no applicable career-feed exemption is recorded",
    },
    {
        "company": "Lyft", "hosts": ("lyft.com",), "boards": (("greenhouse", "lyft"),),
        "policy_url": "https://www.lyft.com/terms",
        "reason": "Terms restrict automated access without prior express permission; no applicable career-feed exemption is recorded",
    },
    {
        "company": "Steel", "hosts": ("steel.dev",), "boards": (("ashby", "steel"),),
        "policy_url": "https://steel.dev/terms",
        "reason": "Website terms restrict automated access; no applicable employer career-feed exemption is recorded",
    },
)


def _ats_board(parts, host):
    segments = normpath(unquote(parts.path)).strip("/").casefold().split("/")
    if host == "boards-api.greenhouse.io" and segments[:2] == ["v1", "boards"] and len(segments) > 2:
        return "greenhouse", segments[2]
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"}:
        if segments[0] == "embed":
            return "greenhouse", parse_qs(parts.query).get("for", [""])[0].casefold()
        return "greenhouse", segments[0]
    if host == "api.ashbyhq.com" and segments[:2] == ["posting-api", "job-board"] and len(segments) > 2:
        return "ashby", segments[2]
    if host == "jobs.ashbyhq.com":
        return "ashby", segments[0]
    return None


def source_restriction(url: str) -> dict | None:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").casefold().rstrip(".")
    except ValueError:
        return None
    board = _ats_board(parts, host)
    for restriction in _REVIEWED_EMPLOYER_RESTRICTIONS:
        if (board in restriction["boards"] or any(host == blocked or host.endswith("."+blocked)
                                                for blocked in restriction["hosts"])):
            return {
                "permission_status": "BLOCKED_TERMS", "company": restriction["company"],
                "official_url": f"https://{host}{parts.path[:300]}",
                "policy_url": restriction["policy_url"], "policy_reviewed_at": "2026-11-17",
                "policy_review_version": _TERMS_REVIEW_VERSION, "reason": restriction["reason"],
                "missing_capability": "SOURCE_PERMISSION",
                "suggested_method": "Obtain applicable employer permission/exemption or a separately licensed feed before collection",
            }
    if host in {"api.smartrecruiters.com", "jobs.smartrecruiters.com"}:
        return {
            "permission_status": "BLOCKED_ROBOTS",
            "official_url": f"https://{host}{parts.path[:300]}",
            "policy_url": "https://api.smartrecruiters.com/robots.txt",
            "policy_reviewed_at": "2026-11-17",
            "reason": "The supported integration uses the posting API, whose robots rules disallow this collector; no applicable operator permission is recorded",
            "missing_capability": "SOURCE_PERMISSION",
            "suggested_method": "Obtain applicable permission or a separately permitted employer feed; never impersonate an allowed user agent",
        }
    if any(host == blocked or host.endswith("." + blocked) for blocked in _RESTRICTED_HOSTS):
        return {
            "permission_status": "BLOCKED_TERMS",
            "official_url": f"https://{host}{parts.path[:300]}",
            "policy_url": _NASDAQ_TERMS,
            "policy_reviewed_at": "2026-11-17",
            "reason": "Nasdaq legal terms sections 2 and 7 restrict data capture/extraction; tenant-specific permission is absent",
            "missing_capability": "SOURCE_PERMISSION",
            "suggested_method": "Obtain an applicable permission/exemption or a separately licensed employer feed before collection",
        }
    return None


def assert_source_permitted(url: str) -> None:
    restriction = source_restriction(url)
    if restriction:
        raise ValueError("SOURCE_" + restriction["permission_status"])


def documented_public_api(url: str) -> str | None:
    """Reviewed public GET routes; unavailable robots never grants a whole host.

    A fetched Disallow is evaluated before this exception. These references
    document unauthenticated reads, not an exemption from terms or rate limits.
    """
    import re

    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.username or parts.password or port not in {None, 443}:
        return None
    host = (parts.hostname or "").casefold()
    if host == "boards-api.greenhouse.io" and re.fullmatch(
        r"/v1/boards/[A-Za-z0-9_-]+/jobs(?:/[0-9]+)?/?", parts.path
    ):
        return "https://docs.greenhouse.io/job-board.html"
    if host in {"api.lever.co", "api.eu.lever.co"} and re.fullmatch(
        r"/v0/postings/[A-Za-z0-9_-]+(?:/[A-Za-z0-9-]+)?/?", parts.path
    ):
        return "https://github.com/lever/postings-api"
    if host == "api.ashbyhq.com" and re.fullmatch(
        r"/posting-api/job-board/[A-Za-z0-9_-]+/?", parts.path
    ):
        return "https://developers.ashbyhq.com/docs/public-job-posting-api"
    return None
