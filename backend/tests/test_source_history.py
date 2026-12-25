"""S10.14.04: versions of the public lists. TEST FIXTURE files."""
import gzip
import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.intel import source_history as sh
from app.main import app


def state(on=None):
    with connect() as db:
        return sh.history(db, on)


def test_changes_are_counted_and_nothing_is_written_twice(tmp_path):
    text, table = tmp_path / "sites.txt.gz", tmp_path / "pack.json"
    text.write_bytes(gzip.compress(b"a.example\nb.example\n"))
    table.write_text(json.dumps({"source": "x", "items": [{"address": "1"}, {"address": "2"}, {"address": "3"}]}))
    files = {"t/sites.txt.gz": text, "t/pack.json": table}
    assert (sh.record(files), sh.record(files)) == (2, 0)
    text.write_bytes(gzip.compress(b"b.example\nc.example\nd.example\n"))
    assert sh.record(files) == 1
    top = state()["items"][0]
    assert (top["name"], top["entries"], top["added"], top["removed"]) == ("t/sites.txt.gz", 3, 2, 1)
    assert sh.record({"t/sites.txt.gz": text}) == 1 and sh.record({"t/sites.txt.gz": text}) == 0
    assert state()["items"][0]["gone"] is True
    assert [r["name"] for r in state(date.today() + timedelta(days=1))["items"]] == ["t/sites.txt.gz"]


def test_an_unreadable_file_is_recorded_without_figures(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{broken")
    assert sh.record({"t/bad.json": bad}) == 1
    row = state()["items"][0]
    assert row["sha256"] and row["entries"] is None and row["added"] is None
    bad.write_text('["x"]')
    sh.record({"t/bad.json": bad})
    assert state()["items"][0]["entries"] == 1 and state()["items"][0]["added"] is None


def test_the_application_records_its_lists_at_start_and_an_early_date_is_unknown():
    with TestClient(app) as client:
        pass
    d = client.get("/api/v1/intel/source-history").json()
    names = {r["name"]: r for r in d["items"]}
    assert names["intel/open_lists/phishing_domains.txt.gz"]["entries"] > 50_000 and "intel/open_lists/phishing_domains.json" not in names and "intel/open_lists/crypto_complaints_meta.json" not in names
    old = client.get("/api/v1/intel/source-history?on=2020-01-01").json()
    assert old["before_records"] is True and old["items"] == []
    assert client.get("/api/v1/intel/source-history?on=never").status_code == 422
    with connect() as db, pytest.raises(Exception, match="append-only"):
        db.execute("DELETE FROM bundled_source_versions")


def test_a_failure_does_not_stop_the_start(monkeypatch):
    monkeypatch.setattr(sh, "_files", lambda: 1 / 0)
    sh.record_at_start()
