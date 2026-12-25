"""Synthetic risk-score contract cases; they are not incident ground truth."""
from datetime import datetime, timedelta, timezone

import pytest

from app.intel import risk


def score_case(**overrides):
    args = {
        "sanctions": {"classification": "No match found", "dataset_available": True},
        "exposure": {},
        "behaviour": {"sample_transfers": 5, "triggered": []},
        "labels": [],
        "counterparty_labels": {},
        "coverage": {"transfers": 5, "complete_history": True},
        "counterparties": [],
        "last_seen": None,
    }
    args.update(overrides)
    return risk.wallet_risk(**args)


@pytest.mark.parametrize(
    ("score", "expected"),
    [(0, "Low"), (24.99, "Low"), (25, "Medium"), (59.99, "Medium"),
     (60, "High"), (89.99, "High"), (90, "Critical")],
)
def test_provisional_band_boundaries(score, expected):
    assert risk.band(score) == expected


def test_missing_sanctions_dataset_never_becomes_low():
    result = score_case(
        sanctions={"classification": "Insufficient data", "dataset_available": False},
        coverage={"transfers": 0, "complete_history": None},
        behaviour=None,
    )
    assert result["band"] == "Insufficient data"
    assert result["score"] is None


def test_confirmed_match_keeps_critical_override():
    result = score_case(sanctions={
        "classification": "Confirmed sanctions address match",
        "dataset_available": True,
        "confirmed": [{"entity_name": "SYNTHETIC TEST ENTITY"}],
        "potential": [],
    })
    assert result["band"] == "Critical"
    assert result["score"] >= 90
    assert result["overrides"]


def test_direct_sanctioned_counterparty_keeps_high_override():
    result = score_case(
        exposure={"direct_sanctioned": [{"address": "synthetic-fixture-address"}]},
        coverage={"transfers": 5, "complete_history": True},
    )
    assert result["band"] == "High"
    assert result["score"] >= 60
    assert result["overrides"]


def test_label_reliability_is_applied_to_category_risk():
    result = score_case(labels=[{
        "category": "scam",
        "classification": "COMMUNITY LABEL",
        "label": "Synthetic community label",
        "source": "TEST FIXTURE",
    }])
    factor = next(item for item in result["factors"] if item["factor"] == "attribution")
    assert factor["score"] == 42.5  # 85 category risk × 0.5 community reliability
    assert factor["evidence"] == ["Synthetic community label (COMMUNITY LABEL, TEST FIXTURE)"]


def test_recency_alone_does_not_raise_risk():
    result = score_case(last_seen=datetime.now(timezone.utc).isoformat())
    factor = next(item for item in result["factors"] if item["factor"] == "recency")
    assert factor["score"] == 0
    assert result["score"] == 0
    assert result["band"] == "Low"


def test_potential_match_plus_partial_source_coverage_is_reproducible():
    recent = (datetime.now(timezone.utc) - timedelta(days=365)).isoformat()
    result = score_case(
        sanctions={"classification": "Potential match", "dataset_available": True},
        coverage={"transfers": 50, "complete_history": False},
        last_seen=recent,
    )
    # A possible sanctions match keeps a minimum score of 40 (Medium) until an analyst reviews it.
    assert result["score"] == 40
    assert result["band"] == "Medium"
    assert any("minimum score of 40" in note for note in result["overrides"])


def test_sanctions_floor_does_not_replace_or_recalculate_behaviour():
    sample = {"sample_transfers": 12, "triggered": ["rapid_movement", "possible_layering"]}
    for classification in ("Confirmed sanctions address match", "No match found", "Insufficient data"):
        result = score_case(behaviour=sample, sanctions={"classification": classification,
                                                       "dataset_available": True})
        factors = {f["factor"]: f for f in result["factors"]}
        assert factors["behaviour"]["score"] == 50
        if classification == "Confirmed sanctions address match":
            assert result["score"] >= 90
        elif classification == "Insufficient data":
            assert factors["sanctions"]["contribution"] is None
            # risk-0.5: behaviour sets no minimum, so without sanctions data there is no score instead of a behaviour-only 50
            assert result["score"] is None and result["band"] == "Insufficient data" and not result["overrides"]
        else:
            assert factors["sanctions"]["score"] == 0 and result["score"] < 90
