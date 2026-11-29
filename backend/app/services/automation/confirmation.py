"""Decide whether an observed page proves that an application was submitted.

A submission is confirmed only when, *after* the submit click, the page no
longer shows the application form and either the portal's confirmation URL is
reached or a known confirmation phrase is quoted verbatim from the visible text.
Anything else is ``SUBMISSION_UNVERIFIED`` and is never retried automatically.

The "verbatim quote from the page" rule follows autoapply-agent's
``portal/learn.py::check_submitted`` design (MIT); no code is copied and no
model is consulted here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

CONFIRMATION_PHRASES = (
    "thank you for applying",
    "thanks for applying",
    "your application has been submitted",
    "your application was successfully submitted",
    "application submitted",
    "we have received your application",
    "we've received your application",
    "application received",
)
CONFIRMATION_URL_PATTERNS: dict[str, tuple[str, ...]] = {
    "GREENHOUSE": (r"/confirmation(?:$|[/?#])",),
    "LEVER": (r"/thanks(?:$|[/?#])",),
    "ASHBY": (r"/application/?success", r"/confirmation(?:$|[/?#])"),
    "GENERIC": (),
}
_RECEIPT = re.compile(r"(?:confirmation|reference|application)\s*(?:number|no\.?|id|#)\s*[:#]?\s*([A-Z0-9][A-Z0-9-]{3,40})", re.IGNORECASE)
_NEGATIVE = re.compile(r"\b(error|required|please (?:fix|correct|complete)|could not be submitted|try again)\b", re.IGNORECASE)
_EXPLICIT_FAILURE = re.compile(
    r"\b(?:application (?:was |has )?not (?:been )?submitted|could not be submitted|"
    r"unable to submit|submission (?:failed|unsuccessful))\b", re.IGNORECASE,
)


@dataclass(frozen=True)
class ConfirmationResult:
    confirmed: bool
    reason: str
    quote: str | None = None
    receipt_id: str | None = None
    url_matched: bool = False


def evaluate(
    *,
    portal: str,
    submit_clicked: bool,
    url_before: str,
    url_after: str,
    page_text: str,
    form_still_present: bool,
) -> ConfirmationResult:
    if not submit_clicked:
        return ConfirmationResult(False, "Submit was not clicked.")
    try:
        before, after = urlsplit(url_before), urlsplit(url_after)
        def origin(parts):
            return parts.scheme.casefold(), (parts.hostname or "").casefold(), parts.port or (443 if parts.scheme == "https" else 80)
        if before.scheme not in {"http", "https"} or not before.hostname or origin(before) != origin(after):
            return ConfirmationResult(False, "Confirmation left the application origin.")
    except ValueError:
        return ConfirmationResult(False, "Confirmation URL is invalid.")
    text = " ".join(page_text.split())
    lowered = text.casefold()
    if _EXPLICIT_FAILURE.search(text):
        return ConfirmationResult(False, "The page explicitly reports a failed submission.")
    url_matched = url_after != url_before and any(
        re.search(pattern, after.path)
        for pattern in CONFIRMATION_URL_PATTERNS.get(portal, ())
    )
    quote = next((phrase for phrase in CONFIRMATION_PHRASES if phrase in lowered), None)
    if quote is not None:
        start = lowered.index(quote)
        quote = text[start : start + len(quote)]
    receipt = _RECEIPT.search(text)
    if form_still_present:
        return ConfirmationResult(False, "The application form is still on the page.", quote, None, url_matched)
    if quote is None and not url_matched:
        return ConfirmationResult(False, "No confirmation message or confirmation page was observed.")
    if quote is None and _NEGATIVE.search(text):
        return ConfirmationResult(False, "The page shows an error instead of a confirmation.", None, None, url_matched)
    return ConfirmationResult(
        True,
        "Confirmation observed on the page after submission.",
        quote,
        receipt.group(1) if receipt else None,
        url_matched,
    )

