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


def test_addresses_that_prove_themselves_are_taken_and_unreadable_ones_are_reviewed():
    data = _file(
        _row("RUS1", "TEST EXCHANGE LTD", other=f"Entity with the following crypto wallet addresses: {TRON}; {EVM}"),
        _row("RUS1", "TEST EXCH", name_type="Alias"),
        _row("RUS2", "TEST PERSON", reasons="Mentions reference 98450A0B899H9EED3B354XYZabcdef1234 and passport 1234567890123456789012345678"),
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


def _base58(version: int, seed: str) -> str:
    import hashlib

    from app.chains.validation import b58encode
    raw = bytes([version]) + hashlib.sha256(seed.encode()).digest()[:20]
    return b58encode(raw + hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4])


def test_the_untidy_forms_of_the_real_list_are_read():
    """2026-12-25: 52 of the 59 addresses of the real list were missed because of these forms. The addresses here are invented."""
    from app.intel.safe_monitor import to_checksum
    t, b = [_base58(0x41, f"t{i}") for i in range(6)], [_base58(5, "b0"), _base58(0, "b1")]
    e = [to_checksum("0x" + _hex) for _hex in ("ab12" * 10, "cd34" * 10)]
    unquoted = f"2026-12-01;GHR1;;;TEST MARKET LTD;;;;;;Primary Name;Rights;Associated with the following crypto addresses:{t[0]}; {t[1]};{t[2]}.;\"Reasons; with a semicolon\";26/03/2026"
    data = _file(
        unquoted,
        f'2026-12-01;CTD1;;;SURNAME;First;;;;;Primary Name;Terror;"the following crypto wallets are owned by X: (1) ETH: {e[0]} (2) USDT:  {t[3]} (3) BTC: {b[0]}";"";27/03/2024',
        f'2026-12-01;RUS7;;;GLUED LTD;;;;;;Primary Name;Russia;"wallet addresses: {t[4]}{t[5]} {b[1]}{b[1]} {e[1]}{e[1]}Glued is";"";26/05/2026',
        '2026-12-01;RUS8;;;PLAIN WORDS LTD;;;;;;Primary Name;Russia;"Digital address: bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4 Payments";"";26/05/2026',
    )
    parsed = uk_sanctions.parse(data)
    got = {a["address"]: a for a in parsed["addresses"]}
    assert set(got) == {*t, *b, *e, "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"} and parsed["needs_review"] == []
    assert got[t[2]]["date_designated"] == "26/03/2026" and got[t[2]]["entity_name"] == "TEST MARKET LTD"  # the columns behind the text are right again
    assert got[t[3]]["entity_name"] == "First SURNAME" and t[5] in got[t[5]]["excerpt"] and parsed["report_date"] == "18-Dec-2026"


def test_a_wrong_character_or_a_transaction_is_not_an_address_but_is_shown_for_review():
    broken = TRON[:-1] + ("a" if TRON[-1] != "a" else "b")
    from app.intel.safe_monitor import to_checksum
    flipped = to_checksum("0x" + "ab12" * 10).swapcase().replace("0X", "0x")
    parsed = uk_sanctions.parse(_file(_row("RUS1", "A LTD", other=f"wallet address {broken}"), _row("RUS2", "B LTD", other=f"wallet address {flipped}"),
                                      _row("RUS3", "C LTD", reasons="transaction 0x" + "ab" * 32)))
    assert parsed["addresses"] == [] and [r["entity_uid"] for r in parsed["needs_review"]] == ["RUS1", "RUS2"]


def test_a_version_of_the_first_reader_is_read_again_at_once():
    uk_sanctions.ingest(_file(_row("RUS1", "TEST LTD", other=f"wallet address {TRON}")), "file:ok")
    assert uk_sanctions.refresh_due() is False
    with connect() as db:
        db.execute("UPDATE sanctions_versions SET publish_date=NULL WHERE source=?", (uk_sanctions.SOURCE,))
    assert uk_sanctions.refresh_due() is True
