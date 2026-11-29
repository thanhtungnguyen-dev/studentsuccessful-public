"""Bounded, offline-only extraction of employer *leads* from permitted directories.

No candidate is a verified employer, authorized source, or eligible opening.
Network fetches happen separately through the existing pinned public transport.
"""

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from backend.app.ingestion.public_http import public_url

MAX_DIRECTORY_HTML = 768 * 1024
MAX_ANCHORS = 1600
MAX_LEADS = 100
MAX_DIRECTORY_PAGES = 50
MAX_DIRECTORY_CONTINUATIONS = 4
_WEBFLOW_PAGE_KEY = re.compile(r"[a-f0-9]{8}_page")
_EXCLUDED = (
    "linkedin.com", "facebook.com", "instagram.com", "twitter.com",
    "x.com", "youtube.com", "tiktok.com",
    "mailto:", "javascript:", "indeed.com", "glassdoor.com",
    "ziprecruiter.com", "jobbank.gc.ca",
    "laws-lois.justice.gc.ca", "laws.justice.gc.ca", "canlii.org",
    "cookiedatabase.org", "cookiebot.com", "onetrust.com", "maps.google.com",
    "maps.app.goo.gl", "googletagmanager.com", "google-analytics.com",
)
_GENERIC_LABELS = {
    "web", "website", "company website", "careers", "jobs", "apply", "learn more",
    "view", "view jobs", "read more", "visit site", "visit website",
    "homepage", "details", "profile", "see more", "join", "explore",
    "view profile", "view business", "read more about these purposes",
    "privacy policy", "terms and conditions", "home", "portfolio", "our companies",
    "about the company", "the founders", "all", "next", "previous", "back to top",
    "our startups", "our members", "our portfolio", "company directory", "member directory",
    "business directory", "directory", "en", "fr", "english", "francais", "français",
}
_WEBSITE_LABELS = {"web", "website", "company website", "visit website", "visit site", "homepage"}
_PROFILE_LABELS = {"learn more", "read more", "view", "view profile", "view business",
                   "profile", "details", "see more"}
_VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
              "meta", "param", "source", "track", "wbr"}
_CARD_CLASSES = {
    "card", "cards", "company-card", "member-card", "portfolio-card", "startup-card",
    "w-dyn-item", "cn-entry", "jet-listing-grid__item",
    "directory-single",
}
_FOOTER_CLASSES = {"footer", "site-footer", "global-footer", "page-footer"}
_PROFILE_SEGMENTS = {"companies", "company", "startups", "startup", "members", "portfolio"}
_CAREER_TERMS = (
    "career", "job openings", "job listings", "job-listings", "jobs",
    "open roles", "open positions", "current openings", "work with us",
    "work-with-us", "join our team", "internship", "co-op", "opportunities",
    "join us", "employment", "view jobs", "see openings",
    "carrières", "carrieres", "emplois", "offres d'emploi", "stages",
    "nous rejoindre", "recrutement",
)


@dataclass(frozen=True)
class EmployerLead:
    company: str
    url: str
    stage: str  # DIRECTORY_PROFILE, FRONTIER, CAREER


@dataclass
class _Card:
    headings: list[tuple[int, str]] = field(default_factory=list)

    def company(self) -> str | None:
        if not self.headings:
            return None
        # A company title outranks lower-level season/description headings.
        rank = min(level for level, _ in self.headings)
        names = {name for level, name in self.headings if level == rank}
        return next(iter(names)) if len(names) == 1 else None


@dataclass
class _Element:
    tag: str
    ignored: bool
    card: _Card | None


def _label(value: str) -> str:
    """Compare CTA text despite arrows, punctuation and presentation whitespace."""
    return " ".join("".join(char if char.isalnum() else " " for char in value.casefold()).split())


class _Links(HTMLParser):
    def __init__(self, *, directory=False):
        super().__init__(convert_charrefs=True)
        self.directory = directory
        self.links: list[tuple[str, str, _Card | None]] = []
        self.stack: list[_Element] = []
        self.overflow = 0
        self.href = None
        self.text: list[str] = []
        self.link_card = None
        self.anchor_depth = 0
        self.anchor_headings = _Card()
        self.heading_tag = None
        self.heading_card = None
        self.heading_text: list[str] = []
        self.heading_depth = 0

    def _card(self):
        return next((item.card for item in reversed(self.stack) if item.card), None)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.overflow or len(self.stack) >= 128:
            if tag not in _VOID_TAGS:
                self.overflow += 1
            return
        ignored = bool(self.stack and self.stack[-1].ignored) or tag in {"script", "style", "template"}
        if self.directory:
            classes = set((attrs.get("class") or "").casefold().split())
            ignored |= (
                tag in {"header", "nav", "footer", "aside"}
                or attrs.get("role") in {"navigation", "banner", "contentinfo", "complementary"}
                or attrs.get("aria-hidden") == "true" or "hidden" in attrs
                or any(token.startswith(("cookie", "consent", "cmplz", "onetrust")) for token in classes)
                or any(token == chrome or token.startswith((chrome + "-", chrome + "_"))
                       for token in classes for chrome in _FOOTER_CLASSES)
            )
            is_card = (
                tag in {"article", "li", "tr"} or attrs.get("role") == "listitem"
                or bool(classes.intersection(_CARD_CLASSES))
            )
        else:
            is_card = False
        if tag not in _VOID_TAGS:
            self.stack.append(_Element(tag, ignored, _Card() if is_card and not ignored else None))
        if ignored:
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.heading_tag, self.heading_card = tag, self._card()
            self.heading_text, self.heading_depth = [], len(self.stack) - 1
        if tag == "a" and self.href is None and len(self.links) < MAX_ANCHORS:
            href = attrs.get("href")
            self.href = href if isinstance(href, str) else None
            self.text = []
            self.link_card, self.anchor_depth = self._card(), len(self.stack) - 1
            self.anchor_headings = _Card()

    def handle_data(self, data):
        if self.overflow or self.stack and self.stack[-1].ignored:
            return
        if self.href is not None:
            self.text.append(data)
        if self.heading_tag:
            self.heading_text.append(data)

    def handle_endtag(self, tag):
        if tag in _VOID_TAGS:
            return
        if self.overflow:
            self.overflow -= 1
            return
        index = next((i for i in range(len(self.stack) - 1, -1, -1) if self.stack[i].tag == tag), None)
        if index is None:
            return
        if tag == self.heading_tag:
            name = " ".join(" ".join(self.heading_text).split())
            if self.heading_card is not None and _is_named_company(name):
                self.heading_card.headings.append((int(tag[1]), name))
            if self.href is not None and self.heading_depth > self.anchor_depth and _is_named_company(name):
                self.anchor_headings.headings.append((int(tag[1]), name))
            self.heading_tag = None
        if tag == "a" and self.href is not None:
            label = " ".join(" ".join(self.text).split())
            if self.directory and self.anchor_headings.headings:
                # Whole-card links (e.g. Volta) also contain logo initials,
                # descriptions and Visit Website text. Only their own heading
                # may name the company; conflicting headings are not evidence.
                company = self.anchor_headings.company()
                if company is None:
                    self.href = None
                else:
                    label = company
            if self.href is not None:
                self.links.append((self.href, label, self.link_card))
        if index <= self.anchor_depth:
            self.href = None
            self.text = []
        if index <= self.heading_depth:
            self.heading_tag = None
        del self.stack[index:]


def _safe_href(source_url: str, href: str) -> str | None:
    try:
        url = urljoin(source_url, href)
        p = urlsplit(url)
        if p.scheme != "https" or p.fragment or p.query:
            return None
        public_url(url)
        host = (p.hostname or "").casefold()
        if any(host == domain or host.endswith("." + domain) for domain in _EXCLUDED):
            return None
        if re.fullmatch(r"(?:[a-z0-9-]+\.)*google\.[a-z.]{2,6}", host) and (
            p.path == "/maps" or p.path.startswith("/maps/")
        ):
            return None
        if host == "goo.gl" and p.path.startswith("/maps/"):
            return None
        return url
    except (ValueError, UnicodeError, TypeError):
        return None


def _matches_cta_label(normalized: str, labels: set[str] | frozenset[str]) -> bool:
    if normalized in labels:
        return True
    tokens = normalized.split()
    if len(tokens) >= 2 and len(tokens) % 2 == 0:
        half = len(tokens) // 2
        if tokens[:half] == tokens[half:] and " ".join(tokens[:half]) in labels:
            return True
    return False


def _is_named_company(text: str) -> bool:
    normalized = _label(text)
    if re.fullmatch(r"(?:page|pg)\s+\d+", normalized):
        return False
    return 2 <= len(text) <= 140 and not _matches_cta_label(normalized, _GENERIC_LABELS) and any(
        ch.isalpha() for ch in text
    )


def _same_employer_domain(source: str, target: str) -> bool:
    a = (urlsplit(source).hostname or "").lower()
    b = (urlsplit(target).hostname or "").lower()
    # Exact domain and employer-owned subdomains. ATS cross-domain links are
    # recognized independently through source_detection, not guessed here.
    return a == b or b.endswith("." + a) or a.endswith("." + b)


class _PageLinks(HTMLParser):
    """Capture visible pagination anchors without treating navigation as employers."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.links = []
        self.active = None
        self.label = []
        self.overflow = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.overflow or len(self.stack) >= 128:
            if tag not in _VOID_TAGS:
                self.overflow += 1
            return
        ignored = bool(self.stack and self.stack[-1][1]) or (
            tag in {"script", "style", "template"} or "hidden" in attrs
            or attrs.get("aria-hidden") == "true"
        )
        if tag not in _VOID_TAGS:
            self.stack.append((tag, ignored))
        if ignored or len(self.links) >= MAX_ANCHORS:
            return
        if tag in {"a", "link"} and isinstance(attrs.get("href"), str):
            if "disabled" in attrs or attrs.get("aria-disabled") == "true":
                return
            if tag == "link":
                if "next" in attrs.get("rel", "").casefold().split():
                    self.links.append((attrs["href"], "next", attrs))
            elif self.active is None:
                self.active, self.label = attrs, []

    def handle_data(self, data):
        if self.active is not None and not self.overflow and not (
            self.stack and self.stack[-1][1]
        ):
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag in _VOID_TAGS:
            return
        if self.overflow:
            self.overflow -= 1
            return
        index = next((i for i in range(len(self.stack) - 1, -1, -1)
                      if self.stack[i][0] == tag), None)
        if index is None:
            return
        if tag == "a" and self.active is not None:
            self.links.append((self.active["href"], " ".join(self.label).strip(), self.active))
            self.active, self.label = None, []
        del self.stack[index:]


def _directory_page_parts(url):
    """Strict public directory page identity; unknown query parameters stay rejected."""
    public_url(url)
    p = urlsplit(url)
    if p.scheme != "https" or p.fragment:
        raise ValueError("Unsafe directory continuation")
    fields = parse_qsl(p.query, keep_blank_values=True, max_num_fields=3)
    params = dict(fields)
    if len(params) != len(fields):
        raise ValueError("Duplicate directory query fields")
    selector = params.pop("_site", None)
    if selector is not None and not (
        p.hostname == "residents.voltaeffect.com" and p.path == "/" and selector == "residents"
    ):
        raise ValueError("Unknown directory selector")
    if params:
        if len(params) != 1 or not all(
            key in {"page", "paged"} or _WEBFLOW_PAGE_KEY.fullmatch(key) for key in params
        ):
            raise ValueError("Unknown directory query fields")
        key, number = next(iter(params.items()))
        path, style = p.path.rstrip("/"), "query:" + key
    else:
        match = re.fullmatch(r"(.*)/page/([1-9][0-9]?)/?", p.path)
        path, number, style = (match[1], match[2], "path") if match else (p.path.rstrip("/"), "1", "root")
    if not re.fullmatch(r"[1-9][0-9]?", number) or int(number) > MAX_DIRECTORY_PAGES:
        raise ValueError("Directory page exceeds bounded continuation")
    return p.netloc.casefold(), path, int(number), style, selector


def valid_directory_next_url(source_url: str, candidate_url: str) -> bool:
    """Only the immediate next visible page in the same origin and directory path."""
    try:
        source, target = _directory_page_parts(source_url), _directory_page_parts(candidate_url)
        return (
            source[:2] == target[:2] and target[2] == source[2] + 1
            and (source[3] == "root" or source[3:] == target[3:])
        )
    except (TypeError, ValueError, UnicodeError):
        return False


def extract_directory_next_pages(directory_url: str, content: str) -> tuple[str, ...]:
    """Bounded observed continuations; never guess pages or combine list axes.

    Webflow directories may publish multiple independent CMS lists on one page.
    Their root may start at most four chains; every continuation is locked to
    its own single query key and retains the existing 50-page bound. Ordinary
    pagination still requires one unambiguous style. These are partial discovery
    frontiers, not a claim that all directory rows or lists were visited.
    """
    parser = _PageLinks()
    parser.feed(content[:MAX_DIRECTORY_HTML])
    candidates = set()
    webflow = set()
    for href, label, attrs in parser.links:
        url = urljoin(directory_url, href)
        if not valid_directory_next_url(directory_url, url):
            continue
        if ("next" in attrs.get("rel", "").casefold().split()
                or _label(label) in {"next", "next page", "suivant", "page suivante"}
                or _label(attrs.get("aria-label", "")) in {"next", "next page"}
                or label.strip().isdigit()):
            parsed = urlsplit(url)
            # Equivalent query ordering/encoding must not create distinct
            # durable page identities or look like conflicting next links.
            query = urlencode(sorted(parse_qsl(parsed.query)))
            normalized = urlunsplit((parsed.scheme, parsed.netloc.casefold(), parsed.path, query, ""))
            if any(_WEBFLOW_PAGE_KEY.fullmatch(key) for key, _ in parse_qsl(parsed.query)):
                # A hash-shaped arbitrary link is not sufficient CMS evidence.
                if "w-pagination-next" in attrs.get("class", "").casefold().split():
                    webflow.add(normalized)
            else:
                candidates.add(normalized)
    if webflow:
        return tuple(sorted(webflow)[:MAX_DIRECTORY_CONTINUATIONS]) if not candidates else ()
    return tuple(candidates) if len(candidates) == 1 else ()


def extract_directory_next_page(directory_url: str, content: str) -> str | None:
    """Compatibility for callers which support only one unambiguous next page."""
    candidates = extract_directory_next_pages(directory_url, content)
    return candidates[0] if len(candidates) == 1 else None


def extract_directory_leads(
    directory_url: str, content: str, *, profile_company: str | None = None,
    limit: int = MAX_LEADS,
) -> tuple[EmployerLead, ...]:
    """Extract distinct externally linked company websites or internal profiles.

    This deliberately has false negatives for JS-only directories. Inventing
    company ownership from a directory path is worse than missing a lead.
    """
    public_url(directory_url)
    if not 1 <= limit <= MAX_LEADS:
        raise ValueError("Directory lead limit must be 1..100")
    if profile_company is not None and not _is_named_company(profile_company):
        # Do not propagate a CTA mislabel already persisted by an older parser.
        return ()
    parser = _Links(directory=True)
    parser.feed(content[:MAX_DIRECTORY_HTML])
    rows: list[EmployerLead] = []
    seen = set()
    host = (urlsplit(directory_url).hostname or "").lower()
    for href, label, card in parser.links:
        url = _safe_href(directory_url, href)
        if url is None or url.rstrip("/") == directory_url.rstrip("/"):
            continue
        parsed = urlsplit(url)
        external = parsed.hostname != host
        normalized_label = _label(label)
        if _matches_cta_label(normalized_label, _WEBSITE_LABELS | _PROFILE_LABELS) or not label:
            # Only a semantic, unambiguous enclosing card can label a CTA.
            # A preceding page heading or URL slug is not employer evidence.
            card_company = card.company() if card is not None else None
            if card_company:
                label = card_company
        if external and profile_company and normalized_label in _WEBSITE_LABELS:
            company, stage = profile_company, "FRONTIER"
        elif external and _is_named_company(label):
            company, stage = profile_company or label, "FRONTIER"
        elif not external and not profile_company and _is_named_company(label):
            parts = {part.casefold() for part in parsed.path.split("/") if part}
            if not parts.intersection(_PROFILE_SEGMENTS):
                continue
            if parts.intersection({"page", "pg"}) or re.search(r"/(?:page|pg|p)/\d+/?$", parsed.path, re.I):
                continue
            company, stage = label, "DIRECTORY_PROFILE"
        else:
            continue
        key = (stage, url)
        if key not in seen:
            seen.add(key)
            rows.append(EmployerLead(company[:150], url, stage))
            if len(rows) >= limit:
                break
    return tuple(rows)


def extract_company_careers(
    homepage: str, content: str, company: str, *, limit: int = 4,
) -> tuple[EmployerLead, ...]:
    """One same-employer-domain navigation hop, never arbitrary recursive crawling."""
    public_url(homepage)
    if not 1 <= limit <= 4:
        raise ValueError("Career hop limit must be 1..4")
    parser = _Links()
    parser.feed(content[:MAX_DIRECTORY_HTML])
    result = []
    seen = set()
    for href, label, _card in parser.links:
        url = _safe_href(homepage, href)
        if url is None or not _same_employer_domain(homepage, url):
            continue
        if url.rstrip("/") == homepage.rstrip("/"):
            continue
        path = urlsplit(url).path.casefold()
        if not any(term in label.casefold() or term.replace(" ", "-") in path for term in _CAREER_TERMS):
            continue
        if url not in seen:
            seen.add(url)
            result.append(EmployerLead(company[:150], url, "CAREER"))
            if len(result) >= limit:
                break
    return tuple(result)
