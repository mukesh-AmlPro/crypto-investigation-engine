"""Customer-specific risk policies (S7.21.10, cited by S11.5.02): stricter only, versioned, tenant-scoped. TEST FIXTURE data."""
import sqlite3

import pytest
from pydantic import ValidationError

from app.intel import customer_policy as cp

USER = {"email": "reviewer@example.test"}


@pytest.fixture()
def db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    yield con
    con.close()


def policy(**kw):
    return cp.PolicyIn(**{"rescreen_days": 7, "hold_from": "High-Risk Exposure", "insufficient_action": "hold",
                          "rationale": "TEST FIXTURE stricter customer", **kw})


def test_a_policy_can_never_relax_the_default_window_or_take_unknown_values():
    for bad in ({"rescreen_days": 0}, {"rescreen_days": cp.DEFAULT_RESCREEN_DAYS + 1}, {"rationale": "no"}, {"extra": 1}):
        with pytest.raises(ValidationError):
            policy(**bad)
    assert cp.validate(policy()) is None
    assert "hold_from" in cp.validate(policy(hold_from="No Direct Match Found"))
    assert "insufficient_action" in cp.validate(policy(insufficient_action="ignore"))


def test_every_change_is_a_new_version_and_tenants_and_customers_stay_apart(db):
    assert cp.current(db, "c1", "t1") == cp.DEFAULT and cp.history(db, "c1", "t1") == []
    cp.save(db, "c1", "t1", policy(), USER)
    latest = cp.save(db, "c1", "t1", policy(rescreen_days=3, rationale="  TEST FIXTURE tighter  "), USER)
    assert (latest["version"], latest["rescreen_days"], latest["rationale"], latest["updated_by"]) == (2, 3, "TEST FIXTURE tighter", USER["email"])
    assert [p["version"] for p in cp.history(db, "c1", "t1")] == [2, 1]
    assert cp.current(db, "c1", "t2") == cp.DEFAULT and cp.current(db, "c2", "t1") == cp.DEFAULT
    cp.delete_all(db, "c1", "t2")  # another tenant's delete removes nothing here
    assert cp.current(db, "c1", "t1")["version"] == 2
    cp.delete_all(db, "c1", "t1")
    assert cp.current(db, "c1", "t1") == cp.DEFAULT


@pytest.mark.parametrize("result,has_addresses,expected", [
    ("Official Sanctions Match", True, "hold"),
    ("Verified Illicit Attribution", True, "hold"),
    ("High-Risk Exposure", True, "hold"),
    ("Suspicious / Under Review", True, "review"),
    ("Insufficient Data", True, "hold"),
    (None, True, "hold"),
    ("No Direct Match Found", True, "none"),
    ("No Direct Match Found", False, "review"),
])
def test_stricter_policy_outcomes(result, has_addresses, expected):
    stricter = {**cp.DEFAULT, "version": 4, "hold_from": "High-Risk Exposure", "insufficient_action": "hold"}
    got = cp.outcome(stricter, result, has_addresses)
    assert got["action"] == expected and got["policy_version"] == 4 and got["label"] == cp.LABELS[expected]


def test_default_still_holds_sanctions_reviews_findings_and_never_calls_clean_results_clearance():
    assert cp.outcome(cp.DEFAULT, "Official Sanctions Match", True)["action"] == "hold"
    assert cp.outcome(cp.DEFAULT, "High-Risk Exposure", True)["action"] == "review"
    assert cp.outcome(cp.DEFAULT, "Insufficient Data", True)["action"] == "review"
    clean = cp.outcome(cp.DEFAULT, "No Direct Match Found", True)
    assert clean["action"] == "none" and "not clearance" in clean["label"]
