"""MBAL full import: every row, dedup, quarantine, resume from checkpoint, verification, lookup (TEST FIXTURE data)."""
import io
import threading
import zipfile

import pytest

from app.db import connect
from app.intel import mbal_import as mi
from app.intel.labels import add_label
from test_case_management import client  # noqa: F401

ETH = "0x" + "ab" * 20
BC1 = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
LOWER_B58 = "1boatslrhtknngkdxeeobr76b53lettpyt"   # lowercased Base58: damaged


def _zip(tmp_path, extra_rows=0):
    rows = ["chain,address,categories,entity,source",
            f"ethereum_mainnet,{ETH},\"scam,phishing\",TEST FIXTURE Ent,external",
            f"ethereum_mainnet,{ETH},\"scam,phishing\",TEST FIXTURE Ent,external",      # exact duplicate
            f"ethereum_mainnet,{ETH},exchange,TEST FIXTURE Ex,other",                     # same address, other label: kept
            f"bitcoin_mainnet,{BC1},sanctioned,,external",
            f"bitcoin_mainnet,{LOWER_B58},cex,,external",
            "polygon_mainnet,0x123,scam,,external",
            "unknown_chain,0x" + "cd" * 20 + ",scam,,external",
            f"bnb_chain_mainnet,0x{'ef' * 20},defi,,external",
            f"avalanche_c_chain,0x{'12' * 20},nft,,external"]
    rows += [f"ethereum_mainnet,0x{i:040x},wallet,,external" for i in range(extra_rows)]
    p = tmp_path / "mbal.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("dataset_10m_ads.csv", "\n".join(rows) + "\n")
    return p


def test_full_import_resume_verify_and_lookup(client, tmp_path, monkeypatch):
    monkeypatch.setattr(mi, "CHECKPOINT", 5)
    monkeypatch.setattr(mi, "EXPECTED_ROWS", 9 + 11)
    z = _zip(tmp_path, extra_rows=11)
    stop = threading.Event()
    stop.set()                                                  # pause at the first checkpoint
    st = mi.run(z, stop=stop)
    assert st["status"] == "paused" and st["rows_done"] == 5
    st = mi.run(z)                                              # resume to the end
    c = st["counters"]
    assert st["status"] == "imported" and st["rows_done"] == 20 and c["rows_read"] == 20
    assert c["quarantined"] == 3 and c["duplicates"] == 1 and c["inserted"] == 16
    assert c["by_network"]["ethereum"] == 14 and c["by_category"]["sanctioned"] == 1 and c["by_category"]["nft"] == 1
    assert any("lowercased" in r for r in c["quarantine_reasons"])
    with connect() as db:
        add_label(db, network="ethereum", address=ETH, label="TEST FIXTURE other source", category="scam",
                  classification="PUBLICLY REPORTED", source="test", evidence_reference="x")
        q = db.execute("SELECT chain, address, reason FROM mbal_quarantine ORDER BY row_no").fetchall()
    assert [r["address"] for r in q] == [LOWER_B58, "0x123", "0x" + "cd" * 20]
    v = mi.verify()
    assert v["passed"], v["checks"]
    assert v["stored_records"] == 16 and v["unique_valid_addresses"] == 15 and v["overlap_with_existing_labels"] == 1
    with connect() as db:
        eth = mi.lookup(db, "ethereum", ETH.upper().replace("0X", "0x"))
        btc = mi.lookup(db, "bitcoin", BC1)
    assert {tuple(x["categories"]) for x in eth} == {("scam", "phishing"), ("exchange",)}
    assert btc[0]["sanctions_note"] and "not a match" in btc[0]["sanctions_note"]
    monkeypatch.setenv("AMLPRO_COMMERCIAL_USE", "1")
    with connect() as db:
        assert mi.lookup(db, "ethereum", ETH) == []
    ds = client.get("/api/v1/intel/data-sources").json()["datasets"]["mbal"]
    assert ds["unique_valid_addresses"] == 15 and ds["quarantined_addresses"] == 3 and ds["verified"] is True


def test_import_endpoints_and_finalize_guard(client):
    st = client.get("/api/v1/admin/datasets/mbal/import-status").json()
    assert "status" in st and "free_bytes" in st
    assert client.post("/api/v1/admin/datasets/mbal/finalize").status_code == 409


def test_finalize_reports_backup_failure_and_keeps_zip(client, tmp_path, monkeypatch):
    from app import backup_ops
    from app.intel import mbal
    monkeypatch.setattr(mi, "CHECKPOINT", 5)
    monkeypatch.setattr(mi, "EXPECTED_ROWS", 9)
    z = _zip(tmp_path)
    mi.run(z)
    assert mi.verify()["passed"]
    staged = mbal.staged_path()
    staged.write_bytes(b"zip")

    def boom():
        raise RuntimeError("TEST FIXTURE backup failure")
    monkeypatch.setattr(backup_ops, "backup_and_drill", boom)
    monkeypatch.setattr(backup_ops, "drill_latest_since", lambda *a: None)
    r = client.post("/api/v1/admin/datasets/mbal/finalize")
    assert r.status_code == 500 and "TEST FIXTURE backup failure" in r.json()["detail"] and staged.exists()
    staged.unlink()


def test_finalize_reuses_fresh_drilled_backup_without_writing_another(client, tmp_path, monkeypatch):
    from app import backup_ops
    from app.intel import mbal
    monkeypatch.setattr(mi, "CHECKPOINT", 5)
    monkeypatch.setattr(mi, "EXPECTED_ROWS", 9)
    mi.run(_zip(tmp_path))
    v = mi.verify()
    assert v["passed"]
    staged = mbal.staged_path()
    staged.write_bytes(b"zip")
    calls = []
    monkeypatch.setattr(backup_ops, "backup_and_drill", lambda: calls.append(1))
    # Wrong row count in the reused backup: not accepted, falls back to a new backup (which here fails), zip kept.
    monkeypatch.setattr(backup_ops, "drill_latest_since", lambda since, table, n: None)
    r = client.post("/api/v1/admin/datasets/mbal/finalize")
    assert r.status_code == 500 and staged.exists() and calls
    monkeypatch.setattr(backup_ops, "drill_latest_since", lambda since, table, n: {
        "backup": "amlpro-backup-x", "reused": True, "drill": {"passed": True, "rows": {"users": 1, table: n}}})
    calls.clear()
    r = client.post("/api/v1/admin/datasets/mbal/finalize")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["backup_reused"] is True and body["zip_deleted"] is True and not staged.exists() and not calls


def test_drill_latest_since_ignores_backups_older_than_verification(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from app import backup_ops
    old = tmp_path / "amlpro-backup-20261201T000000000000Z"
    old.mkdir()
    monkeypatch.setattr(backup_ops, "backups", lambda folder=None: [old])
    monkeypatch.setattr(backup_ops, "restore_drill", lambda t: (_ for _ in ()).throw(AssertionError("must not drill")))
    assert backup_ops.drill_latest_since(datetime(2026, 12, 19, tzinfo=timezone.utc), "mbal_labels", 1) is None
    assert backup_ops.backup_time(old) == datetime(2026, 12, 1, tzinfo=timezone.utc)
