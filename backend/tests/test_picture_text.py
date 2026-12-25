"""S8.20.02: text that a browser read in a picture. The server checks it; it never repairs a reading on its own. TEST FIXTURE values only."""
import hashlib
import json
import random
import sys
from pathlib import Path

import pytest

from app import picture_text as pt
from app.db import connect
from app.picture_text import Piece, Trials, check, state, suggestion
from test_case_bundle import ADDR, MATE, TX, _as, client  # noqa: F401

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import picture_text_benchmark as made_up  # noqa: E402

EVM = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
TRON = "TJRabPrwbZy45sbavfcjinPJC18kjpRTv8"
SEGWIT = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"
TAPROOT = "bc1p5cyxnuxmeuwuvkwfem96lqzszd02n6xdcjrs20cac6yqjjwudpxqkedrcr"


def run(*parts, line=0):
    return [Piece(line=line + i, readings=[p] if isinstance(p, str) else p) for i, p in enumerate(parts)]


def one(*parts):
    return check([""] * 9, [run(*parts)])


def test_what_a_checksum_proves_is_told_apart_from_a_format():
    assert [state(x) for x in (ADDR, EVM, TRON, SEGWIT, TAPROOT, SEGWIT.upper())] == ["valid"] * 6
    assert [state(x) for x in (EVM.lower(), "0x" + EVM[2:].upper(), TX, "0x" + "ab" * 32, "41" + "ab" * 20, "7sYaQ6pnmq6bciUQ4sdCVic2boDdaVMFbQNH9trPcDjj")] == ["none"] * 6
    wrong = (EVM.replace("d8d", "d8D"), TRON[:-1] + "9", SEGWIT[:-1] + "p", "0x" + "g" * 40, TX[:-1], "hello", "x4833911E837a24E693F7d92b8fBAGGe99cBEBa4bcde",
             "ybe1qku9y9r2djw98d56erffr22na3dgxpveah7skti")
    assert "solana" in pt.detect(wrong[-1])  # by length alone the last one is a Solana key; it is a damaged bc1 address
    assert [state(x) for x in wrong] == [None] * 8


@pytest.mark.parametrize("right, read", [
    (ADDR, None), (TRON, "TJRabPrwbZy45sbavfcjinPJCl8kjpRTv8"), (TRON, "TJRabPrwbZy4Ssbavfcj1nPJC18kjpRTv8"), (SEGWIT, "be1qarOsrrr7xfkvy5l643lydnw9re59gtzzwfSmdq"),
    (TAPROOT, "bclpScyxnuxmeuwuvkwfem96lqzszdO2n6xdcjrs20cac6yqjjwudpxqkedrcr")])
def test_a_look_alike_spelling_is_a_suggestion_beside_what_was_read(right, read):
    read = read or right.replace("1", "l", 1)
    got = one(read)["candidates"]
    assert len(got) == 1 and got[0]["reference"] == right and got[0]["read_as"] == read and got[0]["checksum"] == "valid"


def test_the_weak_checksum_of_ethereum_allows_no_guessing():
    """One in some thousand wrong spellings passes, so only characters that a reading really has are put together."""
    a, b = "OxdBdA6BF26964aF9D7eEd9e03E53415D37aA96045", "Oxd8dA6BF26964aF9D7eEd9eO3E53415D37aA96O45"
    assert one([a])["candidates"] == [] and one([a])["unclear"]
    got = one([a, b])["candidates"][0]
    assert got["reference"] == EVM and got["read_as"] == a
    few = "0x" + "1234567890" * 3 + "123456A890"  # a single capital letter proves next to nothing
    assert state("0x" + pt.eip55(few[2:])) in ("none", None) and state(EVM) == "valid"


def test_a_letter_read_twice_is_found():
    assert one("TJRabPrwbZzy45sbavfcjinPJC18kjpRTv8")["candidates"][0]["reference"] == TRON
    assert one("bcl1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdqtoday")["candidates"][0]["reference"] == SEGWIT


def test_a_reading_that_fits_its_checksum_wins_and_needs_no_suggestion():
    got = one(["TJRabPrwbZy45sbavfcjinPJCI8kjpRTv8", TRON, "TJRabPrwbZy45sbavfcjinPJC1BkjpRTv8"])["candidates"][0]
    assert (got["reference"], got["read_as"], got["checksum"], got["other_readings"]) == (TRON, None, "valid", [])


def test_no_look_alike_is_tried_where_no_checksum_can_confirm_it():
    for broken in (EVM.lower().replace("0", "O", 1), "1a" * 31 + "la", EVM.lower()[:-1]):
        got = one(broken)
        assert got["candidates"] == [] and got["unclear"][0]["readings"] == [broken]


def test_two_possible_spellings_are_no_suggestion(monkeypatch):
    monkeypatch.setattr(pt, "_base58", lambda code, trials, deep: {ADDR, TRON})
    assert suggestion(["T" * 34], Trials()) is None


def test_random_mistakes_never_become_an_address():
    """Wrong characters that do not look alike: nothing may be offered."""
    r = random.Random(3)
    for kind in made_up.CHECKED:
        for _ in range(6):
            value = list(made_up.value(kind, r))
            for i in r.sample(range(6, len(value)), 5):
                value[i] = {"0": "7", "a": "k", "k": "a"}.get(value[i], "a" if value[i] != "a" else "k")
            assert one("".join(value))["candidates"] == []


def test_a_code_goes_on_in_the_next_line_only_when_it_fits():
    assert [(c["reference"], c["lines"]) for c in one(EVM[:33], EVM[33:])["candidates"]] == [(EVM, [0, 1])]
    assert [(c["reference"], c["lines"]) for c in one(ADDR, TRON)["candidates"]] == [(ADDR, [0]), (TRON, [1])]
    assert [c["reference"] for c in one(TRON, "and")["candidates"]] == [TRON]
    long = "0x" + "1a" * 32
    assert [c["kind"] for c in one(long[:42], long[42:])["candidates"]][0] == "transaction"
    cut = one(long[:42], long[42:60] + "l" + long[61:])  # the first 42 characters alone look like an address
    assert cut["candidates"] == [] and cut["unclear"][0]["lines"] == [0, 1]


def test_readings_that_differ_are_shown():
    a, b = TX, TX[:9] + ("0" if TX[9] != "0" else "1") + TX[10:]
    got = one([a, b, a])["candidates"][0]
    assert got["reference"] == a and got["other_readings"] == [b] and got["checksum"] == "none"
    assert one("1a" * 30 + "1A1a")["candidates"][0]["reference"] == "1a" * 32  # capital letters mean nothing in a hash


def test_websites_are_read_from_the_lines():
    got = {c["reference"]: c for c in check(["Open https://secure-", "release.example/claim now", "hxxp://bad[.]example/x", "https://pay.example", "today"], [])["candidates"]}
    assert set(got) == {"secure-release.example", "bad.example", "pay.example"}
    assert got["secure-release.example"]["lines"] == [0, 1] and got["pay.example"]["other_readings"] == ["pay.exampletoday"]


def test_the_work_for_one_request_is_bounded():
    trials = Trials()
    pt.codes([run("1" + "oO0SsZz2cCuUvVwWxXkKpP8Bg9qe1iI" + str(i % 10)) for i in range(60)], trials)
    assert trials.left > -pt.MAX_TRIALS // 4  # it stops soon after the limit


def test_only_the_case_team_and_only_counts_are_kept(client, monkeypatch, tmp_path):  # noqa: F811
    cid = client.post("/api/v1/cases", json={"title": "Picture case"}).json()["id"]
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40

    def add(name, data):
        r = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": (name, data)})
        assert r.status_code == 201, r.text
        return f"/api/v1/cases/{cid}/evidence/files/{r.json()['id']}/picture-text"
    url, note = add("chat.png", png), add("note.txt", b"just text")
    body = {"sha256": hashlib.sha256(png).hexdigest(), "program": "Tesseract 4.1.1", "lines": ["My secret words " + TRON], "corrected": 1, "runs": [[{"line": 0, "readings": [TRON]}]]}
    d = client.post(url, json=body).json()
    assert [c["reference"] for c in d["candidates"]] == [TRON] and d["filename"] == "chat.png" and d["candidates"][0]["networks"] == ["tron"]
    with connect() as db:
        rows = [r[0] for r in db.execute("SELECT details_json FROM audit_log WHERE action='evidence.picture_text_read'")]
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='case_links'").fetchone() or not db.execute("SELECT 1 FROM case_links WHERE case_id=?", (cid,)).fetchone()
        everything = " ".join(str(tuple(r)) for r in db.execute("SELECT * FROM audit_log"))
    assert len(rows) == 1 and TRON not in everything and "secret words" not in everything
    kept = json.loads(rows[0])
    assert (kept["lines"], kept["lines_corrected"], kept["candidates"], kept["checksum_valid"], kept["unclear"]) == (1, 1, 1, 1, 0)
    custody = client.get(url.replace("picture-text", "custody")).json()["events"]
    assert any("recognised in the investigator's browser" in e["label"] for e in custody)
    assert client.post(url, json={**body, "sha256": "0" * 64}).status_code == 409
    assert client.post(note, json={**body, "sha256": hashlib.sha256(b"just text").hexdigest()}).status_code == 415
    for bad in ({"runs": [[{"line": 5, "readings": [TRON]}]]}, {"runs": [[{"line": 0, "readings": ["a" * 200]}]]}, {"lines": ["a" * 100_001], "runs": []}, {"extra": 1}):
        assert client.post(url, json={**body, **bad}).status_code == 422
    with connect() as db:
        db.execute("UPDATE evidence_files SET sha256=? WHERE original_filename='chat.png'", ("0" * 64,))
        db.commit()
    assert client.post(url, json={**body, "sha256": "0" * 64}).status_code == 409  # the stored file no longer matches its record
    _as(monkeypatch, MATE)
    assert client.post(url, json=body).status_code in (403, 404)


def test_adding_checks_format_and_checksum_again(client):  # noqa: F811
    cid = client.post("/api/v1/cases", json={"title": "Add case"}).json()["id"]

    def add(kind, network, reference):
        return client.post(f"/api/v1/cases/{cid}/links", json={"kind": kind, "network": network, "reference": reference, "note": "x"}).status_code
    assert add("wallet", "tron", TRON[:-1] + "9") == 422 and add("wallet", "ethereum", EVM.replace("d8d", "d8D")) == 422 and add("wallet", "tron", TRON) == 201
    assert add("transaction", "bitcoin", TX[:-1] + "l") == 422 and add("transaction", "ethereum", TX) == 422 and add("transaction", "bitcoin", TX) == 201


def test_the_published_measurement_is_the_one_shown():
    """The figures in the interface come from this file; a checksum format must never let a wrong reading through."""
    d = json.loads((Path(__file__).parents[2] / "docs" / "benchmarks" / "picture_text.json").read_text())
    assert d["pictures"] >= 40 and d["refused_by_security_policy"] == 0
    assert not {k for k in d["with_checksum"] if "wrong" in k} and d["offered_but_not_in_the_picture"] == 0
    for name, digest in d["files"].items():
        assert hashlib.sha256((Path(__file__).parents[2] / "frontend" / "vendor" / "tesseract" / name).read_bytes()).hexdigest() == digest
