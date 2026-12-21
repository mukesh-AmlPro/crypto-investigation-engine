"""S7.9 UK Sanctions List ingestion: synthetic TEST FIXTURE file in the published column layout."""
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import sanctions, uk_sanctions
from app.main import app

TRON = "TJqUC56SDZ373JYRurzXtMcor2HQvN9BaU"   # format-valid TRON address used only as fixture text
EVM = "0x" + "ab" * 20
HEADER = ("Last Updated;Unique ID;OFSI Group ID;UN Reference Number;Name 6;Name 1;Name 2;Name 3;Name 4;Name 5;Name type;"
          "Regime Name;Other Information;UK Statement of Reasons;Date Designated")


def _file(*rows):
    return ("Report Date: 18-Dec-2026\n" + HEADER + "\n" + "\n".join(rows) + "\n").encode()


def _row(uid, name, other="", reasons="", name_type="Primary name"):
    return f'2026-12-01;{uid};;;"{name}";;;;;;{name_type};Russia;"{other}";"{reasons}";01/12/2026'


def test_only_validated_addresses_next_to_wallet_wording_are_taken():
    data = _file(
        _row("RUS1", "TEST EXCHANGE LTD", other=f"Entity with the following crypto wallet addresses: {TRON}; {EVM}"),
        _row("RUS1", "TEST EXCH", name_type="Alias"),
        _row("RUS2", "TEST PERSON", reasons=f"Mentions reference {TRON} without any matching wording"),
        _row("RUS3", "TEST CO", other="wallet address: notanaddress123"),
    )
    parsed = uk_sanctions.parse(data)
    assert parsed["entities"] == 3
    got = {a["address"]: a for a in parsed["addresses"]}
    assert set(got) == {TRON, EVM}
    assert got[TRON]["entity_name"] == "TEST EXCHANGE LTD" and "tron" in got[TRON]["networks"]
    assert "ethereum" in got[EVM]["networks"] and "near" not in got[EVM]["networks"]
    assert got[TRON]["networks"] == ["tron"]
    assert [r["entity_uid"] for r in parsed["needs_review"]] == ["RUS3"]


def test_ingest_screens_labels_and_removes_on_next_version():
    r = uk_sanctions.ingest(_file(_row("RUS1", "TEST EXCHANGE LTD", other=f"crypto wallet address {TRON}")), "file:test")
    assert r["added"] == 1
    with connect() as db:
        m = sanctions.screen_address(db, "tron", TRON)
        assert m["classification"] == "Confirmed sanctions address match"
        assert m["confirmed"][0]["source"] == "UK Sanctions List" and "gov.uk" in m["confirmed"][0]["source_url"]
        assert db.execute("SELECT COUNT(*) FROM address_labels WHERE origin='uk_sanctions' AND active=1").fetchone()[0] == 1
        # OFAC status is unaffected by the UK version
        assert sanctions.snapshot_state(db)["last_successful_update"] is None
    r2 = uk_sanctions.ingest(_file(_row("RUS9", "OTHER LTD")), "file:test2")
    assert r2["removed"] == 1
    with connect() as db:
        assert sanctions.screen_address(db, "tron", TRON)["classification"] == "Historical exposure"


def test_bad_or_empty_file_keeps_previous_version():
    uk_sanctions.ingest(_file(_row("RUS1", "TEST EXCHANGE LTD", other=f"wallet address {TRON}")), "file:ok")
    for bad in (b"not a sanctions file", _file()):
        try:
            uk_sanctions.ingest(bad, "file:bad")
            raise AssertionError("should fail")
        except ValueError:
            pass
    resp = TestClient(app).get("/api/v1/admin/sanctions/uk")
    assert resp.status_code == 200, resp.text
    status = resp.json()
    assert [a["address"] for a in status["addresses"]] == [TRON] and status["last_failure"]["error"]


def test_uk_match_keeps_its_version_without_ofac_coverage():
    version = uk_sanctions.ingest(_file(_row("RUS1", "TEST ENTITY", other=f"wallet address {TRON}")), "file:test")
    response = TestClient(app).post("/api/v1/intel/screen", json={
        "network": "tron", "addresses": [TRON], "check_exposure": False,
    })
    assert response.status_code == 200, response.text
    result = response.json()["results"][0]
    assert result["status"] == "Official Sanctions Match"
    evidence = result["sanctions"]
    assert evidence["dataset_available"] is False
    assert evidence["confirmed"][0]["source"] == sanctions.UK_SOURCE
    assert evidence["confirmed"][0]["last_version"] == version["version_id"]
    assert "OFAC screening could not run" in evidence["sync_status"]["warning"]
    assert any("OFAC" in gap for gap in result["data_gaps"])
