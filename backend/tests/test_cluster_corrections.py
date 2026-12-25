"""S3.16: change rules, evidence against joining, and corrections of a Bitcoin group that are kept as versions. TEST FIXTURE transactions."""
import json
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.chains.utxo import utxo_transfers
from app.db import connect
from app.intel import cluster_corrections as cc, routes
from app.main import app
from test_monitoring import INV, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

SEED, PEER, OTHER, NEW, SHOP = "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2", "1CounterpartyXXXXXXXXXXXXXXXUWLpVr", "12cbQLTFMXRnSzktFkuoG3eHoMeFtpTu3S", "1PMycacnJaSqwwJqjawXBErnLsZ7RkXUAs", "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy"
T1, T2, T3 = ("%064x" % i for i in (1, 2, 3))
URL = f"/api/v1/intel/clusters/bitcoin/{SEED}"


def rows(tx, inputs, outputs, status="confirmed"):
    adapter = SimpleNamespace(id="bitcoin", symbol="BTC", decimals=8, source_name=lambda: "TEST FIXTURE")
    return utxo_transfers(adapter, tx, inputs, outputs, SEED, timestamp="2026-01-01T00:00:00+00:00", block=1, fee="0", status=status)


@pytest.fixture
def client(monkeypatch):
    pages = {SEED: rows(T1, [(SEED, 60), (PEER, 60)], [(SHOP, 70), (SEED, 40)]) + rows(T2, [(SEED, 50), (OTHER, 50)], [(SHOP, 45), (NEW, 45)]) + rows(T3, [(SEED, 50)], [(SHOP, 20), (NEW, 29)])}

    class Node:
        family = "UTXO"
        validate = staticmethod(str)
        source_name = staticmethod(lambda: "TEST FIXTURE")

        async def history(self, address, limit):
            return {"items": pages.get(address, []), "complete_history": True, "source": "TEST FIXTURE"}
    monkeypatch.setattr(routes, "get_adapter", lambda network: Node())
    as_user(INV)
    return TestClient(app)


def fix(client, action="exclude", tx=T1, after=0, reason="two people paid together"):
    return client.post(URL + "/corrections", json={"action": action, "tx_hash": tx, "reason": reason, "after_version": after})


def test_group_change_and_what_speaks_against_joining(client):
    d = client.get(URL).json()
    p = d["entity_profile"]
    assert [c["address"] for c in d["candidates"]] == [PEER] and p["possible_change"][0] == {"address": SEED, "tx_hash": T1, "confidence": "low", "source": "TEST FIXTURE"}
    assert p["not_joined"] == [{"address": OTHER, "evidence": [{"tx_hash": T2, "reason": "possible_coinjoin"}]}]
    assert [(x["address"], x["tx_hash"]) for x in p["same_form_outputs"]] == [(NEW, T3)] and NEW not in p["candidate_addresses"]
    assert "never adds an address" in p["rules"]["change"] and p["latest_version"] == 0


def test_a_correction_is_kept_undone_and_every_version_can_be_shown(client):
    assert fix(client).json()["version"] == 1
    d = client.get(URL).json()
    assert d["candidates"] == [] and d["entity_profile"]["not_joined"][0]["address"] in (PEER, OTHER) and d["entity_profile"]["excluded_transactions"] == [T1]
    assert {"tx_hash": T1, "reason": "excluded_by_a_person"} in [e for x in d["entity_profile"]["not_joined"] for e in x["evidence"]] and d["expanded_addresses"] == 1
    assert fix(client, "restore", after=1, reason="checked with the client").status_code == 201
    d = client.get(URL).json()
    assert [c["address"] for c in d["candidates"]] == [PEER] and [c["action"] for c in d["entity_profile"]["corrections"]] == ["exclude", "restore"]
    assert d["entity_profile"]["corrections"][0]["created_by"] == INV["email"]
    old = client.get(URL + "?version=1").json()
    assert old["candidates"] == [] and old["entity_profile"]["correction_version"] == 1 and old["entity_profile"]["latest_version"] == 2
    assert client.get(URL + "?version=3").status_code == 422
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='cluster.corrected'").fetchone()[0] == 2
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM cluster_corrections")


def test_wrong_corrections_are_refused(client):
    assert fix(client, "restore").status_code == 409 and fix(client, after=4).status_code == 409 and fix(client, tx="x").status_code == 422 and fix(client, reason="      ").status_code == 422
    assert fix(client).status_code == 201 and fix(client, after=1).status_code == 409
    assert client.post(URL.replace("bitcoin", "litecoin") + "/corrections", json={"action": "exclude", "tx_hash": T1, "reason": "a reason", "after_version": 0}).status_code == 422
    assert client.post(URL.replace(SEED, "nonsense") + "/corrections", json={"action": "exclude", "tx_hash": T1, "reason": "a reason", "after_version": 0}).status_code == 422


def test_a_person_cannot_bring_a_coinjoin_back_and_workspaces_are_apart(client):
    fix(client, tx=T2)
    fix(client, "restore", T2, 1)
    assert OTHER not in client.get(URL).json()["entity_profile"]["candidate_addresses"]
    fix(client, after=2)
    as_user({**INV, "tenant_id": "other"})
    p = client.get(URL).json()["entity_profile"]
    assert p["corrections"] == [] and p["candidate_addresses"] == [PEER]


def test_labels_that_speak_against_a_group_are_said(client, monkeypatch):
    from app.intel import labels
    monkeypatch.setattr(labels, "labels_for", lambda db, net, members, tenant: {PEER: [{"label": "Shop X", "category": "exchange", "classification": "c", "source": "s"}], SEED: [{"label": "Person Y", "category": "other"}]})
    warnings = json.dumps(client.get(URL).json()["entity_profile"]["label_warnings"])
    assert "different labels" in warnings and "many customers" in warnings


def test_a_session_is_needed():
    app.dependency_overrides.clear()
    assert TestClient(app).post(URL + "/corrections", json={}).status_code in (401, 403)
