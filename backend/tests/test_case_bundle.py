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
    try:
        (root / paths[0]).symlink_to(tmp_path / "outside.txt")
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise
        # Windows without symlink privileges still exercises a real linked file.
        (root / paths[0]).hardlink_to(tmp_path / "outside.txt")
    code, out = _verify(root)
    assert code == 1 and out.count("UNSAFE   path") == 3 and "UNSAFE   link" in out and "CHANGED  manifest.json" in out, out
    (root / "manifest.json").write_text("[1]")
    assert _verify(root)[0] == 1


def test_offline_verifier_refuses_hardlinked_evidence_even_if_bytes_match(tmp_path, monkeypatch):
    from app import case_bundle_verify as verifier

    root = tmp_path / "bundle"
    root.mkdir()
    outside = tmp_path / "source"
    outside.write_bytes(b"evidence")
    (root / "proof.txt").hardlink_to(outside)
    manifest = {"files": [{"path": "proof.txt", "size": 8, "sha256": sha256(b"evidence").hexdigest()}]}
    manifest["content_sha256"] = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    (root / "manifest.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(verifier, "file_hash", lambda path: pytest.fail("linked evidence was opened"))
    problems = verifier.check(root)
    assert len(problems) == 1 and "UNSAFE   link" in problems[0] and "proof.txt" in problems[0]


def test_offline_verifier_refuses_linked_manifest_before_parsing_it(tmp_path):
    from app import case_bundle_verify as verifier

    root = tmp_path / "bundle"
    root.mkdir()
    outside = tmp_path / "source"
    outside.write_text("invalid JSON")
    (root / "manifest.json").hardlink_to(outside)
    problems = verifier.check(root)
    assert len(problems) == 1 and "UNSAFE   link" in problems[0] and "manifest.json" in problems[0]


def test_offline_verifier_rejects_a_linked_parent_without_descending_into_it(tmp_path, monkeypatch):
    from app import case_bundle_verify as verifier

    root = tmp_path / "bundle"
    folder = root / "external"
    folder.mkdir(parents=True)
    (folder / "proof.txt").write_bytes(b"evidence")
    (folder / "private.txt").write_bytes(b"never list")
    manifest = {"files": [{"path": "external/proof.txt", "size": 8, "sha256": sha256(b"evidence").hexdigest()}]}
    manifest["content_sha256"] = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    (root / "manifest.json").write_text(json.dumps(manifest))
    original = verifier.os.lstat

    def metadata(path, *args, **kwargs):
        if str(path) == str(folder):
            from types import SimpleNamespace
            import stat
            return SimpleNamespace(st_mode=stat.S_IFLNK, st_nlink=1)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(verifier.os, "lstat", metadata)
    monkeypatch.setattr(verifier, "file_hash", lambda path: pytest.fail("read through linked parent"))
    problems = verifier.check(root)
    assert any("UNSAFE   link" in p and "external/proof.txt" in p for p in problems)
    assert not any("private.txt" in p for p in problems)


def test_offline_verifier_reports_an_incomplete_directory_scan(tmp_path, monkeypatch):
    from app import case_bundle_verify as verifier

    manifest = {"files": []}
    manifest["content_sha256"] = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))

    def unreadable(root, onerror):
        onerror(PermissionError("cannot inspect a directory"))
        return iter(())

    monkeypatch.setattr(verifier.os, "walk", unreadable)
    assert any("UNREAD" in p for p in verifier.check(tmp_path))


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


# ---------------------------------------------------------------- S1.14: a bundle with ticked values blacked out
MAIL, PHONE = "victim@example.test", "98765 43210"


def _case_with_values(client):
    cid = client.post("/api/v1/cases", json={"title": f"Loss of {MAIL}", "description": f"Call {PHONE}"}).json()["id"]
    inv = client.post("/api/v1/workspace/investigations", json={
        "title": f"Trace for {MAIL}", "network": "bitcoin", "address": ADDR, "snapshot": {"trace_summary": {"asked_by": "Victim@Example.Test"}, "contact": {"9876543210": ["+91 9876543210", 9876543210]},
                                                                                        "raw_amount": "19876543210", "kept": 7},
        "graph": {"nodes": [{"address": ADDR, "note": MAIL}], "edges": [{"from": ADDR, "to": "b", "tx_hash": "b" * 64, "asset": "BTC", "amount": 1}]}}).json()
    clean = client.post("/api/v1/workspace/investigations", json={"title": "Clean", "network": "bitcoin", "address": ADDR, "snapshot": {"kept": 1}, "graph": {"nodes": [], "edges": []}}).json()
    for i in (inv, clean):
        assert client.post(f"/api/v1/cases/{cid}/links", json={"kind": "investigation", "reference": i["id"]}).status_code == 201
    client.post(f"/api/v1/cases/{cid}/links", json={"kind": "transaction", "network": "bitcoin", "reference": TX, "note": f"paid by {MAIL}"})
    client.post(f"/api/v1/cases/{cid}/decision", json={"decision": "Monitor", "rationale": f"Ask {MAIL}"})
    client.post(f"/api/v1/cases/{cid}/evidence", json={"evidence_type": "document", "label": f"Mail of {MAIL}", "reference": f"mailto:{MAIL}", "description": "x"})
    _upload(client, cid, f"chat {MAIL}.txt", f"from {MAIL}".encode())
    return cid


def _copy(client, cid, **ticks):
    sha = client.get(f"/api/v1/cases/{cid}/report?format=json").json()["content_sha256"]
    r = client.post(f"/api/v1/cases/{cid}/bundle/redacted", json={"content_sha256": sha, **ticks})
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        return r, sha, {n: z.read(n) for n in z.namelist()}


def test_a_blacked_out_bundle_loses_the_values_in_every_file(client, tmp_path):
    cid = _case_with_values(client)
    whole = _bundle(client, cid, files=True)
    assert sum(MAIL.encode() in data for data in whole.values()) >= 6, "the test case has the value in most files"
    r, sha, content = _copy(client, cid, black_out_all=True)
    assert "-blacked-out.zip" in r.headers["content-disposition"] and r.headers["cache-control"] == "no-store"
    everything = b"\n".join(content.values())
    assert not re.search(rb"victim.example\.test", everything, re.I) and not re.search(rb"(?<!\d)98765 ?43210", everything), [n for n, d in content.items() if MAIL.encode() in d]
    assert sha.encode() not in everything, "the hash of the full report would let somebody try short values"
    assert not any(n.startswith("evidence/files/") for n in content)
    register = list(csv.DictReader(io.StringIO(content["evidence/register.csv"].decode())))
    assert register[0]["name"] == "chat [BLACKED OUT: e-mail address].txt" and register[0]["file_in_bundle"] == "no: left out of a blacked-out copy"
    assert register[0]["sha256"] == sha256(f"from {MAIL}".encode()).hexdigest() and register[1]["reference"] == "mailto:[BLACKED OUT: e-mail address]"
    first, second = (json.loads(content[f"investigations/00{i}.json"]) for i in (1, 2))
    phone = "[BLACKED OUT: Indian phone number]"
    assert first["snapshot"]["contact"] == {phone: [phone, phone]} and first["snapshot"]["raw_amount"] == "19876543210" and first["snapshot"]["kept"] == 7, "a longer number stays"
    assert first["snapshot_sha256"].startswith("not given") and first["blacked_out"] is True and second["snapshot_sha256"] == json.loads(whole["investigations/002.json"])["snapshot_sha256"]
    report, manifest = json.loads(content["report/case-report.json"]), json.loads(content["manifest.json"])
    assert [i["snapshot_sha256"][:9] == "not given" for i in report["investigations"]] == [True, False] and report["sensitive_information_check"]["finding_count"] == 0
    assert json.loads(whole["investigations/001.json"])["snapshot_sha256"].encode() not in everything
    assert {x["kind"] for x in manifest["blacked_out"]["removed"]} == {"e-mail address", "Indian phone number"} and manifest["blacked_out"]["still_in_system_fields"] == 0
    assert b"THIS IS A CHANGED COPY" in content["README.txt"] and b"THIS IS A CHANGED COPY" not in whole["README.txt"] and "blacked_out" not in json.loads(whole["manifest.json"])
    for name in ("manifest.json", "report/case-report.json"):
        assert verify_document(json.loads(content[name]))["verdict"] == "authentic", name
    code, out = _verify(_unpack(tmp_path, content))
    assert code == 0, out
    # The case stays as it was; the copy is on record without the values.
    assert client.get(f"/api/v1/cases/{cid}/report?format=json").json()["content_sha256"] == sha
    assert client.get(f"/api/v1/cases/{cid}/exports").json()["items"][1]["what"] == "Offline case bundle, blacked-out copy"
    with connect() as db:
        kept = [json.loads(x[0]) for x in db.execute("SELECT details_json FROM audit_log WHERE action='report.generated' AND details_json LIKE '%offline-bundle%'")]
        assert len(kept) == 1 and kept[0]["full_report_sha256"] == sha and MAIL not in json.dumps(kept) and kept[0]["blacked_out"] == manifest["blacked_out"]["removed"]


def test_one_tick_leaves_the_other_values_and_system_fields_are_counted(client):
    cid = client.post("/api/v1/cases", json={"title": "Two values", "description": f"By {OWNER['email']}, call {PHONE}"}).json()["id"]
    _upload(client, cid, "a.txt", b"A")
    ids = [f["id"] for f in client.get(f"/api/v1/cases/{cid}/report?format=json").json()["sensitive_information_check"]["findings"] if "mail" in f["kind"]]
    _, _, content = _copy(client, cid, black_out=ids)
    report = json.loads(content["report/case-report.json"])
    assert report["case"]["description"] == f"By [BLACKED OUT: e-mail address], call {PHONE}" and report["generated_by"] == OWNER["email"]
    left = json.loads(content["manifest.json"])["blacked_out"]["still_in_system_fields"]
    assert left > report["redaction"]["still_in_other_fields"] > 0 and f"stands {left} time(s) in fields that the system writes" in content["README.txt"].decode(), "the register names the uploader"


def test_a_blacked_out_bundle_is_refused_without_fitting_ticks(client, monkeypatch):
    cid = _case_with_values(client)
    sha, url = client.get(f"/api/v1/cases/{cid}/report?format=json").json()["content_sha256"], f"/api/v1/cases/{cid}/bundle/redacted"
    for body in ({}, {"black_out": []}, {"black_out": ["Case title#9"]}, {"black_out_all": True, "files": True}):
        assert client.post(url, json={"content_sha256": sha, **body}).status_code == 422, body
    assert client.post(url, json={"content_sha256": "0" * 64, "black_out_all": True}).status_code == 409
    with connect() as db:
        assert not db.execute("SELECT 1 FROM case_events WHERE case_id=? AND details_json LIKE '%offline-bundle%'", (cid,)).fetchone()
    _as(monkeypatch, MATE)
    assert client.post(url, json={"content_sha256": sha, "black_out_all": True}).status_code == 404
    client.post(url, json={"content_sha256": sha, "black_out_all": True})
    app.dependency_overrides.pop(get_current_user)
    assert TestClient(app).post(url, json={"content_sha256": sha, "black_out_all": True}).status_code in (401, 403)


def test_a_colleagues_summary_is_covered_too(client, monkeypatch):
    cid = _case_with_values(client)
    client.post(f"/api/v1/cases/{cid}/members", json={"email": MATE["email"], "access": "viewer"})
    _as(monkeypatch, MATE)
    _, _, content = _copy(client, cid, black_out_all=True)
    shared = json.loads(content["investigations/001.json"])
    assert "summary_only" in shared and shared["title"] == "Trace for [BLACKED OUT: e-mail address]" and shared["trace_summary"]["asked_by"].startswith("[BLACKED OUT") and shared["snapshot_sha256"].startswith("not given")
    assert not re.search(rb"victim.example\.test", b"\n".join(content.values()), re.I)
