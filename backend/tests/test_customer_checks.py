"""S9.14.07 and S10.15.08: due-diligence checks per customer and side by side. TEST FIXTURE customers."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.db import connect
from app.intel import customer_checks, customer_risk, screening_queue
from app.intel.designation_notices import ensure_schema as notices_schema
from app.intel.labels import norm
from test_case_bundle import OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import OUTSIDER, STRANGER, be

A, B = "0x" + "1" * 40, "0x" + "2" * 40
URL = "/api/v1/customers"


@pytest.fixture()
def make(client):  # noqa: F811
    be(OWNER)

    def create(name, *addresses):
        cid = client.post(URL, json={"name": name}).json()["id"]
        for a in addresses:
            assert client.post(f"{URL}/{cid}/addresses", json={"network": "ethereum", "address": a}).status_code == 201
        return cid
    return client, create


def screened(address, status="No Direct Match Found", complete=1, days=1, user="admin-1"):
    with connect() as db:
        screening_queue.ensure_schema(db)
        cols = [r[1] for r in db.execute("PRAGMA table_info(screening_results)")]
        row = {"id": str(uuid.uuid4()), "tenant_id": "default", "user_id": user, "network": "ethereum", "address": address, "address_key": norm("ethereum", address), "status": status, "complete": complete,
               "findings_json": "[]", "reasons_json": '["TEST reason"]', "gaps_json": "[]", "methodology_version": "t", "created_at": (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()}
        row = {k: v for k, v in row.items() if k in cols}
        db.execute(f"INSERT INTO screening_results ({','.join(row)}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))


def one(api, cid):
    return next(i for i in api.get(f"{URL}/checks").json()["items"] if i["customer"]["id"] == cid)


def states(item):
    return {k: v["state"] for k, v in item["checks"].items()}


def test_nothing_recorded_is_missing_everywhere(make):
    api, create = make
    empty = one(api, create("Empty"))
    assert set(states(empty).values()) == {"missing"} and empty["result"] is None and empty["not_done"] == list(customer_checks.NAMES)
    fresh = one(api, create("Fresh", A))
    s = states(fresh)
    assert s["addresses"] == "done" and all(s[k] == "missing" for k in ("screening", "transactions", "transfers", "decisions", "policy", "monitoring"))
    assert fresh["result"] == customer_risk.INSUFFICIENT and not fresh["result_complete"]


def test_done_out_of_date_incomplete_and_open(make):
    api, create = make
    cid = create("Mixed", A, B)
    screened(A)
    assert states(one(api, cid))["screening"] == "missing"                     # one of two is not enough
    screened(B, days=40)
    old = one(api, cid)
    assert states(old)["screening"] == "out_of_date" and old["result"] != customer_risk.CLEAN
    screened(B, complete=0)
    assert states(one(api, cid))["screening"] == "done" and states(one(api, cid))["transactions"] == "missing"
    screened(B)
    full = one(api, cid)
    assert (states(full)["transactions"], states(full)["decisions"], full["result_complete"]) == ("done", "done", True) and "policy" in full["not_done"]
    screened(B, "High-Risk Exposure")
    risky = one(api, cid)
    assert states(risky)["decisions"] == "open" and risky["result"] == "High-Risk Exposure" and risky["facts"]["reasons"] == ["TEST reason"]
    with connect() as db:
        notices_schema(db)
        db.execute("INSERT INTO sanctions_designation_notices (id,tenant_id,network,address,version_id,created_at) VALUES ('n','default','ethereum',?,'v','2026')", (A,))
    assert states(one(api, cid))["designations"] == "open"
    api.put(f"{URL}/{cid}/policy", json={"rescreen_days": 5, "hold_from": "High-Risk Exposure", "insufficient_action": "hold", "rationale": "test reason"})
    api.post("/api/v1/watchlist", json={"network": "ethereum", "address": A, "kind": "watch"})
    assert states(one(api, cid))["policy"] == "done" and states(one(api, cid))["monitoring"] == "missing"


def test_a_colleagues_screening_is_not_shown_as_mine(make):
    api, create = make
    cid = create("Shared", A)
    screened(A, user="analyst-1")
    assert states(one(api, cid))["screening"] == "missing" and "colleague" in customer_checks.NOTE


def test_compare_keeps_the_order_and_checks_access(make):
    api, create = make
    ids = [create(f"C{i}", A) for i in range(6)]
    get = lambda user, *q: (be(user), api.get(f"{URL}/compare", params={"id": list(q)}))[1]  # noqa: E731
    r = get(OWNER, ids[2], ids[0])
    assert [i["customer"]["id"] for i in r.json()["items"]] == [ids[2], ids[0]] and "score" not in r.text.replace("no score", "")
    assert get(OWNER, ids[0]).status_code == get(OWNER, *ids).status_code == get(OWNER, ids[0], ids[0]).status_code == 422
    assert get(OUTSIDER, ids[0], ids[1]).status_code == 404 and get(STRANGER, ids[0], ids[1]).status_code == 200
    be(OUTSIDER)
    assert api.get(f"{URL}/checks").json()["items"] == []
