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
