"""S7.18.01: stored scores by month and model version. TEST FIXTURE rows."""
import uuid

from app.db import connect
from app.intel import risk_history, score_drift


def rows(*items, tenant="default"):
    with connect() as db:
        risk_history.ensure_schema(db)
        for wallet, version, band, at in items:
            db.execute("""INSERT INTO wallet_risk_assessments (id,tenant_id,network,address,address_key,methodology_version,score,band,assessment_json,created_at)
                          VALUES (?,?,?,?,?,?,?,?,?,?)""", (str(uuid.uuid4()), tenant, "bitcoin", wallet, wallet, version, 1, band, "{}", at))
        db.commit()
        return score_drift.drift(db, tenant)


def test_last_result_counts_and_moves_of_the_same_wallet():
    d = rows(("a", "v1", "Medium", "2026-11-01"), ("a", "v1", "High", "2026-11-02"), ("b", "v1", "Medium", "2026-11-03"), ("c", "v2", "Low", "2026-12-01"),
             ("a", "v2", "High", "2026-12-02"), ("b", "v2", "Low", "2026-12-02"))
    assert [(g["month"], g["version"], g["wallets"], g["bands"]["High"]) for g in d["groups"]] == [("2026-11", "v1", 2, 1), ("2026-12", "v2", 3, 1)]
    assert "large_change" not in d["groups"][1]  # too few wallets to compare
    assert d["same_wallets"] == [{"from_version": "v1", "to_version": "v2", "wallets": 2, "same_band": 1, "moved": [{"from": "Medium", "to": "Low", "wallets": 1}]}]
    assert rows(tenant="other")["groups"] == []


def test_large_groups_are_compared(monkeypatch):
    first = [(f"w{i}", "v1", "Medium" if i < 15 else "Low", "2026-11-01") for i in range(30)]
    second = [(f"x{i}", "v1", "Medium" if i < 12 else "Low", "2026-12-01") for i in range(30)] + [(f"y{i}", "v2", "Low", "2026-12-02") for i in range(30)]
    d = rows(*first, *second)
    assert [g.get("large_change") for g in d["groups"]] == [None, False, True] and d["groups"][2]["change_points"]["Medium"] == -40.0
    monkeypatch.setattr(score_drift, "MAX_ROWS", 10)
    assert rows()["partial"] is True
