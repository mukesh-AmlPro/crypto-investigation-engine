"""S8.13.01 / S8.16.01: the offline case bundle and its stand-alone checker."""
import csv
import io
import json
import re
import shutil
import subprocess
import sys
import zipfile
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.main import app
from app.report_signing import verify_document
from test_case_management import client  # noqa: F401  (fixture)

OWNER = {"id": "admin-1", "email": "admin@example.test", "display_name": "Owner", "role": "investigator",
         "tenant_id": "default", "is_active": True}
MATE = {"id": "analyst-1", "email": "analyst@example.test", "display_name": "Analyst", "role": "investigator",
        "tenant_id": "default", "is_active": True}
TX = "a" * 64
ADDR = "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"


def _as(monkeypatch, user):
    # Set directly: the client fixture clears it, whereas monkeypatch would put the owner's override back after that, for the next test file.
    app.dependency_overrides[get_current_user] = lambda: user


def _case(client, title="Bundle case"):
    cid = client.post("/api/v1/cases", json={"title": title}).json()["id"]
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "bitcoin",
                                                         "reference": TX, "note": "=HYPERLINK(1)"}).status_code == 201
    inv = client.post("/api/v1/workspace/investigations", json={
        "title": "Trace one", "network": "bitcoin", "address": ADDR, "notes": "PRIVATE-NOTE",
        "snapshot": {"mbal_labels": ["MBAL-SECRET"], "labels": [{"source": "BitcoinHeist", "label": "HEIST-SECRET"}], "kept": 1},
        "graph": {"nodes": [{"address": ADDR}, {"address": "b"}],
                  "edges": [{"from": ADDR, "to": "b", "tx_hash": "b" * 64, "asset": "BTC", "amount": 1}]}}).json()
    assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "investigation", "reference": inv["id"]}).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/decision", json={"decision": "Monitor", "rationale": "Watch it"}).status_code == 200
    return cid


def _upload(client, cid, name, data):
    r = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": (name, data, "text/plain")})
    assert r.status_code == 201, r.text
    return r.json()


def _bundle(client, cid, files=False):
    r = client.get(f"/api/v1/cases/{cid}/bundle", params={"files": files})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/zip" and r.headers["cache-control"] == "no-store"
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        names = z.namelist()
        assert len(names) == len({n.casefold() for n in names})
        for n in names:
            assert not n.startswith("/") and ".." not in n.split("/") and "\\" not in n and ":" not in n
        return {n: z.read(n) for n in names}


def _unpack(tmp_path, content, name="unpacked"):
    root = tmp_path / name
    for path, data in content.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return root


def _verify(root):
    before = sorted((str(p), p.stat().st_mtime_ns) for p in root.rglob("*"))
    run = subprocess.run([sys.executable, "-I", str(root / "verify.py")], capture_output=True, text=True, timeout=60)
    assert sorted((str(p), p.stat().st_mtime_ns) for p in root.rglob("*")) == before, "verify.py wrote something"
    return run.returncode, run.stdout + run.stderr


def test_contents_hashes_signature_and_determinism(client, tmp_path):
    cid = _case(client)
    _upload(client, cid, "statement.txt", b"EVIDENCE-BYTES")
    first = _bundle(client, cid)
    manifest = json.loads(first["manifest.json"])
    assert sorted(f["path"] for f in manifest["files"]) == sorted(set(first) - {"manifest.json"})
    for f in manifest["files"]:
        assert f["sha256"] == sha256(first[f["path"]]).hexdigest() and f["size"] == len(first[f["path"]])
    assert manifest["created_by"] == "admin@example.test" and manifest["amlpro_version"] and manifest["generated_at"]
    assert not any(n.startswith("evidence/files/") for n in first)
    everything = b"".join(first.values())
    for secret in (b"EVIDENCE-BYTES", b"PRIVATE-NOTE", b"MBAL-SECRET", b"HEIST-SECRET", b"storage_key"):
        assert secret not in everything
    assert not re.search(rb"\.enc\b", everything)  # no vault storage path
    register = list(csv.DictReader(io.StringIO(first["evidence/register.csv"].decode())))
    assert register[0]["sha256"] == sha256(b"EVIDENCE-BYTES").hexdigest()
    assert register[0]["size_bytes"] == "14" and register[0]["type"] == "text/plain"
    rows = list(csv.DictReader(io.StringIO(first["transactions.csv"].decode())))
    assert [r["transaction_hash"] for r in rows] == [TX, "b" * 64]
    assert rows[0]["public_explorer"] == f"https://mempool.space/tx/{TX}" and "Trace one" in rows[1]["cited_for"]
    assert json.loads(first["decision-log.json"])[0]["decision"] == "Monitor"
    assert json.loads(first["investigations/001.json"])["parts_left_out"] is True
    assert first["report/case-report.pdf"].startswith(b"%PDF")
    # Both signed files pass the existing public checker.
    for name in ("manifest.json", "report/case-report.json"):
        assert verify_document(json.loads(first[name]))["verdict"] == "authentic", name
    assert client.post("/api/v1/public/report-verify-document", content=first["manifest.json"]).json()["verdict"] == "authentic"
    code, out = _verify(_unpack(tmp_path, first))
    assert code == 0 and out.startswith("OK:"), out
    if shutil.which("sha256sum"):
        root = tmp_path / "unpacked"
        assert subprocess.run(["sha256sum", "--strict", "-c", "SHA256SUMS"], cwd=root, capture_output=True).returncode == 0
    # A second download differs only where the creation time is (report ids and signatures contain it).
    second = _bundle(client, cid)
    assert set(second) == set(first)
    for name in set(first) - {"manifest.json", "SHA256SUMS", "report/case-report.json", "report/case-report.pdf", "report/case-report.html", "README.txt"}:
        assert first[name] == second[name], name
    a, b = (json.loads(x["report/case-report.json"]) for x in (first, second))
    assert a["content_sha256"] == b["content_sha256"]
    history = client.get(f"/api/v1/cases/{cid}/exports").json()["items"]
    assert [h["what"] for h in history] == ["Offline case bundle"] * 2


def test_files_on_hostile_names_audit_and_tamper(client, tmp_path):
    cid = _case(client)
    stored = [_upload(client, cid, f"{i}.txt", f"file {i}".encode()) for i in range(5)]
    hostile = ["../../etc/passwd", "C:\\windows\\evil.txt", "same.txt. . ", "SAME.TXT", "=cmd|x\r\n\u202e.txt"]
    with connect() as db:
        for item, name in zip(stored, hostile):
            db.execute("UPDATE evidence_files SET original_filename=? WHERE id=?", (name, item["id"]))
    content = _bundle(client, cid, files=True)
    paths = sorted(n for n in content if n.startswith("evidence/files/"))
    assert [p.split("/")[-1][:3] for p in paths] == ["001", "002", "003", "004", "005"]
    assert all(p.count("/") == 2 and p.isascii() and not p.endswith((".", " ")) for p in paths)
    assert sorted(content[p] for p in paths) == [f"file {i}".encode() for i in range(5)]
    with connect() as db:
        events = db.execute("SELECT details_json FROM case_events WHERE case_id=? AND event_type='evidence_file_downloaded'",
                            (cid,)).fetchall()
        audited = db.execute("SELECT COUNT(*) FROM audit_log WHERE action='evidence.downloaded'").fetchone()[0]
    assert {json.loads(e[0])["file_id"] for e in events} == {s["id"] for s in stored} and audited == 5
    assert "evidence_file_downloaded" not in content["report/case-report.json"].decode()

    root = _unpack(tmp_path, content)
    assert _verify(root)[0] == 0
    (root / paths[0]).write_bytes(b"changed")
    (root / "added.txt").write_text("extra")
    (root / paths[1]).unlink()
    code, out = _verify(root)
    assert code == 1 and f"CHANGED  '{paths[0]}'" in out and f"MISSING  '{paths[1]}'" in out and "EXTRA    'added.txt'" in out, out

    # A manifest rewritten to point outside the folder is refused without opening the target; links are refused.
    (tmp_path / "outside.txt").write_text("outside")
    root = _unpack(tmp_path, content, "evil")
    manifest = json.loads(content["manifest.json"])
    manifest["files"] += [{"path": p, "sha256": "0" * 64, "size": 1}
                          for p in ("../outside.txt", str(tmp_path / "outside.txt"), "a\\b")]
    (root / "manifest.json").write_text(json.dumps(manifest))
    (root / paths[0]).unlink()
    (root / paths[0]).symlink_to(tmp_path / "outside.txt")
    code, out = _verify(root)
    assert code == 1 and out.count("UNSAFE   path") == 3 and "UNSAFE   link" in out and "CHANGED  manifest.json" in out, out
    (root / "manifest.json").write_text("[1]")
    assert _verify(root)[0] == 1


def test_damaged_or_deleted_evidence_is_not_included(client):
    cid = _case(client)
    bad = _upload(client, cid, "bad.txt", b"original")
    with connect() as db:
        db.execute("UPDATE evidence_files SET sha256=? WHERE id=?", ("0" * 64, bad["id"]))
    content = _bundle(client, cid, files=True)
    assert not any(n.startswith("evidence/files/") for n in content)
    assert "integrity check failed" in content["evidence/register.csv"].decode()
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='evidence.integrity_failure'").fetchone()[0] == 1


def test_who_can_download(client, monkeypatch):
    cid = _case(client)
    _upload(client, cid, "e.txt", b"E")
    _as(monkeypatch, MATE)
    assert client.get(f"/api/v1/cases/{cid}/bundle", params={"files": True}).status_code == 404
    _as(monkeypatch, OWNER)
    client.post(f"/api/v1/cases/{cid}/members", json={"email": MATE["email"], "access": "viewer"})
    _as(monkeypatch, MATE)
    content = _bundle(client, cid, files=True)
    assert json.loads(content["manifest.json"])["created_by"] == MATE["email"]
    # A colleague cannot open somebody else's saved investigation in AMLPro, so the bundle gives the report's summary only.
    shared = json.loads(content["investigations/001.json"])
    assert "summary_only" in shared and "snapshot" not in shared and b'"kept"' not in content["investigations/001.json"]
    assert "b" * 64 in content["transactions.csv"].decode()
    monkeypatch.delenv("AMLPRO_TEST_ALLOW_FREE_DOWNLOADS")
    r = client.get(f"/api/v1/cases/{cid}/bundle")
    assert r.status_code == 402 and "Pro plan" in r.json()["detail"]
    _as(monkeypatch, {**OWNER, "id": "other-1", "tenant_id": "tenant-other", "role": "super_admin"})
    assert client.get(f"/api/v1/cases/{cid}/bundle").status_code == 404
    app.dependency_overrides.pop(get_current_user)
    assert TestClient(app).get(f"/api/v1/cases/{cid}/bundle").status_code == 401  # no session


@pytest.mark.parametrize("files", [False, True])
def test_size_limit(client, monkeypatch, files):
    cid = _case(client)
    _upload(client, cid, "big.txt", b"x" * 5000)
    monkeypatch.setenv("AMLPRO_CASE_BUNDLE_MAX_BYTES", "1000")
    r = client.get(f"/api/v1/cases/{cid}/bundle", params={"files": files})
    assert r.status_code == 413 and "too large for one offline bundle" in r.json()["detail"]
    assert ("without evidence files" in r.json()["detail"]) is files
    with connect() as db:  # a refused bundle releases nothing and records no download
        assert db.execute("SELECT COUNT(*) FROM case_events WHERE case_id=? AND event_type IN "
                          "('report_generated','evidence_file_downloaded')", (cid,)).fetchone()[0] == 0


def test_unsigned_server_says_so(client, monkeypatch):
    monkeypatch.setenv("AMLPRO_REPORT_SIGNING_AUTO", "0")
    content = _bundle(client, _case(client))
    assert json.loads(content["manifest.json"])["signature"]["status"] == "unsigned"
    assert b"NOT SIGNED" in content["README.txt"]
