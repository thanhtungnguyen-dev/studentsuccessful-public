"""Known terms restrictions stop collection before DNS, HTTP or source registration."""

import httpx
import pytest
from sqlalchemy import select

from backend.app.ingestion import public_http
from backend.app.ingestion.employer_directory import EmployerLead
from backend.app.ingestion.source_permissions import source_restriction
from backend.app.models.intelligence import SourceDiscoveryWork, SourceRegistry
from backend.app.services.source_intelligence import enqueue_employer_leads, process_discovery


@pytest.mark.parametrize("url", [
    "https://nasdaq.wd1.myworkdayjobs.com/Global_External_Site",
    "https://verafin.com/careers/", "https://www.nasdaq.com/careers",
])
def test_known_restricted_sources_stop_before_dns(url, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("DNS must not run for a known restricted source")

    monkeypatch.setattr(public_http, "public_addresses", forbidden)
    with pytest.raises(ValueError, match="SOURCE_BLOCKED_TERMS"):
        public_http.public_get(url)
    assert source_restriction(url)["permission_status"] == "BLOCKED_TERMS"


def test_terms_boundary_does_not_match_unrelated_or_lookalike_hosts():
    for url in ["https://notnasdaq.com/", "https://verafin.com.example/", "https://enbridge.wd3.myworkdayjobs.com/enbridge_careers"]:
        assert source_restriction(url) is None


@pytest.mark.parametrize("url", ["https://api.smartrecruiters.com/v1/companies/Example/postings",
                                 "https://jobs.smartrecruiters.com/Example"])
def test_smartrecruiters_known_robots_restriction_stops_before_dns(url, monkeypatch):
    monkeypatch.setattr(public_http, "public_addresses", lambda *a, **kw: pytest.fail("Restricted DNS"))
    with pytest.raises(ValueError, match="SOURCE_BLOCKED_ROBOTS"):
        public_http.public_get(url)
    assert source_restriction(url)["policy_url"] == "https://api.smartrecruiters.com/robots.txt"


def test_smartrecruiters_injected_adapter_cannot_bypass_robots():
    from backend.app.ingestion.live import (
        LiveJobSourceConfig,
        LiveSourceFetchError,
        create_live_adapter,
    )

    with httpx.Client(transport=httpx.MockTransport(lambda r: pytest.fail("Restricted HTTP"))) as client:
        config = LiveJobSourceConfig(key="fixture-smart", family="smartrecruiters", company="Example",
                                    company_identifier="Example", max_postings=2)
        with pytest.raises(LiveSourceFetchError):
            create_live_adapter(config, client=client).fetch_with_metadata()


def test_restricted_workday_post_is_rejected_before_transport(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("No restricted search may be sent")

    monkeypatch.setattr(public_http, "public_addresses", forbidden)
    with pytest.raises(ValueError, match="SOURCE_BLOCKED_TERMS"):
        public_http.public_workday_post_json(
            "https://nasdaq.wd1.myworkdayjobs.com/wday/cxs/nasdaq/Global_External_Site/jobs",
            {"appliedFacets": {}, "limit": 2, "offset": 0, "searchText": ""},
        )


def test_discovery_retains_restriction_as_gap_without_network_or_registration(isolated_database):
    enqueue_employer_leads([EmployerLead("Verafin", "https://nasdaq.wd1.myworkdayjobs.com/Global_External_Site", "CAREER")], "observed-link")

    def forbidden(*args, **kwargs):
        raise AssertionError("Known terms restriction must be checked before any network")

    assert process_discovery(fetch=forbidden, adapter_factory=forbidden) == ["UNSUPPORTED"]
    row = isolated_database.execute(select(SourceDiscoveryWork.state, SourceDiscoveryWork.unsupported)).one()
    assert row.state == "UNSUPPORTED"
    assert row.unsupported["permission_status"] == "BLOCKED_TERMS"
    assert row.unsupported["provider"] == "workday"
    assert not isolated_database.execute(select(SourceRegistry)).all()


def test_diagnostic_proxy_and_injected_adapter_client_cannot_bypass_known_terms():
    from backend.app.ingestion.live import (
        LiveJobSourceConfig,
        LiveSourceFetchError,
        create_live_adapter,
    )
    from scripts.phase4_operational_probe import ProbeNetwork

    host = "nasdaq.wd1.myworkdayjobs.com"
    probe = ProbeNetwork([host])
    with pytest.raises(ValueError, match="SOURCE_BLOCKED_TERMS"):
        probe.get(f"https://{host}/Global_External_Site")
    assert probe.requests == []

    def forbidden(request):
        raise AssertionError("Injected HTTP client must not bypass a known terms restriction")

    with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
        config = LiveJobSourceConfig(key="fixture-nasdaq", family="workday", company="Fixture",
                                    public_board_url=f"https://{host}/Global_External_Site", max_postings=2)
        with pytest.raises(LiveSourceFetchError):
            create_live_adapter(config, client=client).fetch_with_metadata()
