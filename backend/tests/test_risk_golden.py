"""S7.4: every golden case lands in the band an investigator would expect, with the reasons shown."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "golden"))
from risk_harness import CASES, run  # noqa: E402


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_golden_case_band(case):
    r = run(case)
    assert r["band"] in case["expect"], f"{case['id']} {case['name']}: got {r['band']} ({r['score']}), expected {case['expect']}"


def test_every_raised_score_says_why():
    for case in CASES:
        r = run(case)
        weighted_only = not r["overrides"]
        if r["band"] in ("High", "Critical") and weighted_only:
            pytest.fail(f"{case['id']} reached {r['band']} without a stated reason")


def test_golden_set_covers_every_band():
    bands = {b for c in CASES for b in c["expect"]}
    assert {"Low", "Medium", "High", "Critical", "Insufficient data"} <= bands


def test_behaviour_alone_sets_no_minimum_but_real_findings_still_do():
    """risk-0.5, owner decision 2026-12-25."""
    from app.intel.behaviour import ORDINARY
    from app.intel.risk import wallet_risk
    base = dict(sanctions={"classification": "No match found", "dataset_available": True, "confirmed": [], "potential": []}, counterparty_labels={},
                coverage={"transfers": 80, "complete_history": True}, counterparties=[], last_seen=None,
                behaviour={"sample_transfers": 80, "triggered": list(ORDINARY["bitcoin"])})
    clean = wallet_risk(exposure={"direct_sanctioned": [], "direct_high_risk": []}, labels=[], **base)
    assert not clean["overrides"] and next(f for f in clean["factors"] if f["evidence"])["score"] == 100
    mixer = wallet_risk(exposure={"direct_sanctioned": [], "direct_high_risk": []}, labels=[{"category": "mixer", "classification": "OFFICIALLY CONFIRMED", "label": "TEST FIXTURE", "source": "TEST FIXTURE"}], **base)
    assert mixer["score"] >= 75 and mixer["overrides"]
