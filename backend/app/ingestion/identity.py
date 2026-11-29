"""Shared identity facade; versioned implementation keeps migrations reproducible."""
from backend.app.ingestion.identity_v3 import (
    CanonicalIdentityConflict,
    canonical_url,
    canonical_url_fingerprint,
)

__all__ = ["CanonicalIdentityConflict", "canonical_url", "canonical_url_fingerprint"]
