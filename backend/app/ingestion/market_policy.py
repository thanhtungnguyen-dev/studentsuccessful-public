"""One active market; provider and worker infrastructure remains geography-neutral.

Adding another market requires its reviewed policy and permitted sources, then
registration here. No US policy, discovery or configuration is activated.
"""

from importlib import import_module

from backend.app.core.config import settings

_POLICIES = {"CA": "backend.app.ingestion.eligibility_v9"}


def current_policy(market_code=None):
    code = market_code or settings.JOB_MARKET_CODE
    if code not in _POLICIES:
        raise ValueError("No reviewed active job market policy")
    return import_module(_POLICIES[code])
