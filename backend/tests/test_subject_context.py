"""S12.13.01 and S12.13.02: what a person already has on one wallet or transaction. TEST FIXTURE records."""
import uuid

import pytest

from app.db import connect
from app.intel import monitoring, screening_queue
from app.intel.labels import norm
from test_case_bundle import OWNER
from test_case_management import client  # noqa: F401
from test_team_playbooks import ADMIN, OUTSIDER, STRANGER, be

# the public EIP-55 test vector
A, TX = "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed", "0x" + "cD" * 32
URL = "/api/v1/intel/subject"


def get(api, user, ref=A, kind="wallet", network="ethereum"):
    be(user)
    r = api.get(f"{URL}/{network}/{kind}/{ref}")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def world(client):  # noqa: F811
    be(OWNER)
    low = A.lower()
    direct = client.post("/api/v1/cases", json={"title": "Subject case", "network": "Ethereum", "subject_address": low}).json()["id"]
    linked = client.post("/api/v1/cases", json={"title": "Linked case"}).json()["id"]
    for kind, ref in (("wallet", low), ("transaction", TX)):
        assert client.post(f"/api/v1/cases/{linked}/links", json={"kind": kind, "network": "ethereum", "reference": ref}).status_code == 201
    client.post("/api/v1/workspace/watchlist", json={"network": "ethereum", "address": low, "kind": "watch"})
    client.post("/api/v1/workspace/investigations", json={"title": "Saved", "network": "ethereum", "address": low, "snapshot": {}, "graph": {}})
    with connect() as db:
        monitoring.ensure_schema(db)
        screening_queue.ensure_schema(db)
        for i, (owner, address, status, network) in enumerate(((OWNER["id"], low, "open", "ethereum"), (OWNER["id"], low, "resolved", "ethereum"), ("someone", low, "open", "ethereum"), (OWNER["id"], low, "open", "polygon"))):
            db.execute("INSERT INTO monitor_alerts (id,tenant_id,owner_user_id,watch_id,network,address,alert_type,severity,title,tx_hash,status,created_at,updated_at) VALUES (?,'default',?,?,?,?,'t','high','ALERT',?,?,'2026-01-01','x')",
                       (str(i), owner, str(i), network, address, TX.lower(), status))
        for at, status, complete in (("2026-01-01", "High-Risk Exposure", 1), ("2026-02-01", "Insufficient Data", 0)):
            db.execute("INSERT INTO screening_results (id,tenant_id,user_id,network,address,address_key,status,complete,findings_json,reasons_json,gaps_json,methodology_version,created_at) VALUES (?,'default',?,'ethereum',?,?,?,?,'[]','[]','[]','t',?)",
                       (str(uuid.uuid4()), OWNER["id"], low, norm("ethereum", low), status, complete, at))
    return client, direct, linked


def test_a_wallet_in_any_spelling(world):
    api, direct, linked = world
    for ref in (A, A.lower()):
        d = get(api, OWNER, ref)
        assert {c["id"] for c in d["cases"]["items"]} == {direct, linked} and d["alerts"]["open"] == 1 and d["watched_since"] and d["saved_investigations"] == 1
        assert d["screening"]["status"] == "Insufficient Data" and d["screening"]["complete"] is False and d["screening"]["times"] == 2


def test_a_transaction(world):
    api, _, linked = world
    d = get(api, OWNER, TX, "transaction")
    assert [c["id"] for c in d["cases"]["items"]] == [linked] and d["alerts"]["open"] == 1 and d["watched_since"] is None and d["screening"] is None


def test_others_see_nothing_of_it(world):
    api, direct, linked = world
    for user in (STRANGER, OUTSIDER):
        d = get(api, user)
        assert (d["cases"]["count"], d["alerts"]["open"], d["saved_investigations"], d["screening"], d["watched_since"]) == (0, 0, 0, None, None)
    admin = get(api, ADMIN)
    assert admin["cases"]["count"] == 2 and admin["screening"] is None       # own screenings only, also for the Super Admin


def test_no_search_is_used_and_bad_input_is_refused(world):
    api, *_ = world
    get(api, OWNER)
    with connect() as db:
        have = db.execute("SELECT 1 FROM sqlite_master WHERE name='search_usage'").fetchone()
        assert not have or db.execute("SELECT COUNT(*) FROM search_usage").fetchone()[0] == 0
    for path, code in ((f"{URL}/nochain/wallet/{A}", 404), (f"{URL}/ethereum/wallet/0x1234567", 422), (f"{URL}/ethereum/transaction/a'--bbbbbbb", 422), (f"{URL}/ethereum/person/{A}", 422)):
        assert api.get(path).status_code == code, path
