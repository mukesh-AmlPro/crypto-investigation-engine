"""US court-filing and FBI packs, and the Ransomwhere import. Ransomwhere rows are a TEST FIXTURE; no network access."""
import hashlib
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.chains.validation import validate
from app.db import connect
from app.intel import ransomwhere
from app.intel.labels import PACK_DIR, ensure_schema, labels_for, load_official_packs
from app.main import app

SUPER = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin", "tenant_id": "default", "is_active": True}
BTC, ETH = "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2", "0x" + "ab" * 20
FIXTURE = json.dumps({"result": [
    {"address": BTC, "blockchain": "bitcoin", "family": "Test  Locker", "transactions": [{"hash": "x"}]},
    {"address": BTC, "blockchain": "bitcoin", "family": "test locker"}, {"address": ETH, "blockchain": "Ethereum", "family": ""},
    {"address": "not-an-address", "blockchain": "bitcoin", "family": "A"}, {"address": BTC, "blockchain": "unknown", "family": "A"}, "junk"]}).encode()


def _pack(name):
    return json.loads((PACK_DIR / name).read_text(encoding="utf-8"))


def test_forfeiture_pack_is_valid_sourced_and_worded_as_an_allegation():
    pack = _pack("official_us_forfeiture.json")
    assert pack["classification"] == "PUBLICLY REPORTED" and "not a finding of guilt" in pack["analyst_notes"]
    assert len(pack["entries"]) == len({e["address"].lower() for e in pack["entries"]}) == 46
    for e in pack["entries"]:
        validate(e["network"], e["address"])
        assert "alleged" in e["label"].lower() and e["source_url"].startswith("https://") and e["evidence_reference"]
        seized = e["label"].startswith("Seized")
        assert (e["confidence"], e["relationship"]) == (("high", "direct") if seized else ("medium", "indirect"))


def test_the_government_wallet_and_undescribed_addresses_are_left_out():
    listed = {e["address"].lower() for e in _pack("official_us_forfeiture.json")["entries"]}
    assert "0x7f6ed26bb1488d1b420e10d722ef8bdf7d845b31" not in listed          # US Marshals Service wallet
    assert "bc1qvulygn35l3c7uspcj9lvacrzhk6gmccgppar3x" not in listed          # role not stated in the complaint
    assert "0x9f30654d708a2fd0c28855f8a5ee34a0ce0b587c" not in listed


def test_packs_load_once_with_their_evidence():
    fbi = _pack("official_fbi_dprk_2023.json")["entries"]
    with connect() as db:
        load_official_packs(db)
        assert load_official_packs(db)["loaded"] == 0
        [label] = [x for x in labels_for(db, "bitcoin", [fbi[0]["address"]])[fbi[0]["address"]] if x["origin"] == "pack:official-fbi-tradertraitor-2023"]
    assert len(fbi) == 6 and label["classification"] == "OFFICIALLY CONFIRMED" and label["category"] == "hack"


def _client(monkeypatch, body=FIXTURE, status=200, md5=None):
    monkeypatch.setattr(ransomwhere, "MD5", md5 or hashlib.md5(FIXTURE).hexdigest())
    real = httpx.Client
    monkeypatch.setattr(ransomwhere.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(status, content=body))))
    app.dependency_overrides[get_current_user] = lambda: SUPER
    return TestClient(app)


def _count():
    with connect() as db:
        ensure_schema(db)
        return db.execute("SELECT COUNT(*) FROM address_labels WHERE origin='ransomwhere'").fetchone()[0]


def test_import_keeps_valid_rows_credits_the_source_and_can_be_repeated(monkeypatch):
    client = _client(monkeypatch)
    for _ in range(2):
        r = client.post("/api/v1/admin/datasets/ransomwhere/import").json()
        assert r["labels_stored"] == 2 and r["by_network"] == {"bitcoin": 1, "ethereum": 1}
        assert r["parse"] == {"records": 6, "invalid": 2, "unsupported_network": 1, "duplicates": 1}
    assert client.get("/api/v1/admin/datasets/ransomwhere").json()["active_labels"] == 2 == _count()
    with connect() as db:
        [label] = [x for x in labels_for(db, "bitcoin", [BTC])[BTC] if x["origin"] == "ransomwhere"]
    assert label["label"] == "Ransomware payment address (Test Locker)" and "CC BY 4.0" in label["evidence_reference"]
    assert (label["classification"], label["confidence"]) == ("COMMUNITY LABEL", "medium")


@pytest.mark.parametrize("kw,code", [({"md5": "0" * 32}, 422), ({"status": 500}, 502), ({"body": b"x" * 200}, 422)])
def test_a_changed_or_failed_download_imports_nothing(monkeypatch, kw, code):
    before = _count()
    assert _client(monkeypatch, **kw).post("/api/v1/admin/datasets/ransomwhere/import").status_code == code
    assert _count() == before


def test_only_the_super_admin_can_import(monkeypatch):
    client = _client(monkeypatch)
    app.dependency_overrides[get_current_user] = lambda: {**SUPER, "role": "investigator"}
    assert client.post("/api/v1/admin/datasets/ransomwhere/import").status_code == 403
