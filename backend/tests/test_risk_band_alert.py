"""S6.11 risk-change alert for watched wallets. TEST FIXTURE assessments; no provider calls."""
from fastapi.testclient import TestClient

from app.intel import risk_history
from test_monitoring import INV, INV2, W, alerts, as_user, watch  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401
from app.main import app


def _assess(band, score, tenant="default", address=W):
    return risk_history.record_assessment("bitcoin", address, tenant, {
        "band": band, "score": score, "methodology_version": "test-1",
        "factors": [{"factor": "sanctions_exposure", "contribution": score}]})


def test_a_higher_band_on_a_watched_wallet_raises_one_alert():
    as_user(INV)
    client = TestClient(app)
    watch(client)
    _assess("Low", 10)
    assessment_id = _assess("High", 70)
    a = [x for x in alerts(client) if x["alert_type"] == "risk_band_increased"]
    assert len(a) == 1 and a[0]["severity"] == "high" and a[0]["title"] == "Risk band rose from Low to High"
    assert a[0]["details"]["assessment_id"] == assessment_id and a[0]["details"]["contributing_factors"] == ["sanctions_exposure"]
    assert "not proof" in a[0]["details"]["note"]


def test_same_lower_or_insufficient_bands_raise_nothing():
    as_user(INV)
    client = TestClient(app)
    watch(client)
    _assess("High", 70)
    _assess("High", 75)          # same band
    _assess("Medium", 40)        # lower band
    _assess("Insufficient data", None)
    _assess("Critical", 95)      # previous was 'Insufficient data': not a comparable band
    assert [x for x in alerts(client) if x["alert_type"] == "risk_band_increased"] == []


def test_unwatched_wallets_and_other_tenants_are_not_alerted():
    as_user(INV)
    client = TestClient(app)
    watch(client)
    _assess("Low", 5, address="tb1-not-watched")
    _assess("Critical", 95, address="tb1-not-watched")
    _assess("Low", 5, tenant="tenant-b")
    _assess("Critical", 95, tenant="tenant-b")
    assert [x for x in alerts(client) if x["alert_type"] == "risk_band_increased"] == []
