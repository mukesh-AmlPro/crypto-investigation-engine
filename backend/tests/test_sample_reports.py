"""S12.17.06 and S12.10.01: public samples and demo from invented data."""
import base64
import hashlib
import json
import re
import sys
import zlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.report_signing import recompute_content_hash

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import build_sample_reports as samples  # noqa: E402

FOLDER = ROOT / "frontend" / "samples"
api = TestClient(app)


def pages(pdf: bytes) -> list[bytes]:
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        try:
            text = zlib.decompress(base64.a85decode(m[1].strip().removesuffix(b"~>")))
        except ValueError:
            continue
        if b"BT" in text:
            out.append(text)
    assert len(out) == len(re.findall(rb"/Type /Page\b", pdf))
    return out


def check(folder: Path):
    index = json.loads((folder / "index.json").read_text())
    assert index["notice"] == samples.SAMPLE and [s["name"] for s in index["samples"]] == list(samples.CASES)
    for s in index["samples"]:
        assert [f["kind"] for f in s["files"]] == ["pdf", "html", "json", "txt"]
        for f in s["files"]:
            data = (folder / f["file"]).read_bytes()
            assert hashlib.sha256(data).hexdigest() == f["sha256"] and len(data) == f["bytes"]
            if f["kind"] == "pdf":
                assert all(p.count(samples.SAMPLE.encode()) >= 2 for p in pages(data))
            else:
                assert samples.SAMPLE in data.decode()
        report = json.loads((folder / f"{s['name']}.json").read_text())
        assert report["content_sha256"] == recompute_content_hash(report) and report["signature"]["status"] == "unsigned"


def test_the_published_files_are_marked_and_complete():
    check(FOLDER)


def test_the_real_report_code_builds_them(tmp_path, monkeypatch):
    monkeypatch.setenv("AMLPRO_CASES_DB_PATH", str(tmp_path / "s.sqlite3"))
    samples.build(tmp_path / "out")
    check(tmp_path / "out")
    for name in samples.CASES:   # the published samples have the shape that a report has today
        new, old = (json.loads((f / f"{name}.json").read_text()) for f in (tmp_path / "out", FOLDER))
        assert new.keys() == old.keys(), "Run python scripts/build_sample_reports.py"
        assert new["findings"].keys() == old["findings"].keys() and [w.keys() for w in new["wallets"]] == [w.keys() for w in old["wallets"]]


def test_nothing_real_is_in_them():
    for path in FOLDER.iterdir():
        if path.suffix == ".pdf":
            continue
        text = path.read_text()
        for found in set(re.findall(r"0x[0-9a-fA-F]{40,64}", text)):
            assert bytes.fromhex(found[2:]).startswith(b"SAMPLE-"), (path.name, found)
        assert not re.search(r"\b(?:bc1[0-9a-z]{20,}|[13][1-9A-HJ-NP-Za-km-z]{25,34}|T[1-9A-HJ-NP-Za-km-z]{33})\b", text)
        assert set(re.findall(r"[\w.+-]+@[\w.-]+", text)) <= {"investigator@sample.invalid"} and not re.search(r"AML-20\d{6}|INV-20\d{6}", text)


def test_a_real_report_has_no_mark():
    from app.case_report import report_pdf
    from app.case_report_html import report_html
    real = json.loads((FOLDER / "approval-phishing.json").read_text())
    del real["sample"]
    assert not any(samples.SAMPLE.encode() in p for p in pages(report_pdf(real))) and samples.SAMPLE not in report_html(real).decode()


@pytest.mark.parametrize("path,words", [("/sample-reports", "No wallet, person or company in them exists"), ("/demo", "Nothing is looked up")])
def test_the_pages(path, words):
    r = api.get(path)
    assert r.status_code == 200 and words in r.text and "NOT A REAL CASE" in r.text
    assert api.get("/dashboard/samples/index.json").status_code == api.get("/dashboard/samples/approval-phishing.pdf").status_code == 200


def test_the_demo_asks_nobody():
    js = (ROOT / "frontend" / "demo.js").read_text()
    assert not re.search(r"fetch|XMLHttpRequest|sendBeacon|WebSocket|EventSource|import\(|localStorage|sessionStorage|cookie|https?:", js) and not re.search(r"0x[0-9a-fA-F]{6}", js)
