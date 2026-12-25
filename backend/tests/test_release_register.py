"""S12.16.01 and S12.16.02: the register shows the tracker of today, accepts nothing by itself, and keeps a person's decision with its reason."""
import csv
import importlib.util
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import release_register as rr
from app.auth import get_current_user, require_recent_authentication
from app.db import connect
from app.main import app

ROOT = Path(__file__).resolve().parents[2]
URL = "/api/v1/admin/release-register"
ADMIN = {"id": "rr-admin", "email": "owner@example.test", "role": "super_admin", "tenant_id": "default", "is_active": 1}
spec = importlib.util.spec_from_file_location("amlpro_roadmap_rr", ROOT / "scripts" / "roadmap.py")
roadmap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(roadmap)


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: ADMIN
    app.dependency_overrides[require_recent_authentication] = lambda: True
    with connect() as db:
        rr.ensure_schema(db)
        db.execute("DELETE FROM tracker_decisions")
    yield TestClient(app)
    app.dependency_overrides.clear()


def entry(client, wanted):
    return next(e for e in client.get(URL).json()["entries"] if wanted(e))


def test_copy_is_the_tracker_of_today():
    assert roadmap.REGISTER_TARGET.read_text(encoding="utf-8") == roadmap.register_text(roadmap.load()), "run python scripts/roadmap.py"


def test_every_status_says_who_comes_next_and_only_the_tracker_accepts():
    data = roadmap.load()
    item = next(i for s in data["sections"] for i in s["items"] if len(i.get("subtasks", [])) > 2)
    item.update(status="CODE COMPLETE", evidence="2026-12-01 (PR #12): x. 2026-12-20 (#765, live): y; issue #144", next="\u2014")
    item["subtasks"][0].update(status="IN PROGRESS")
    for child in item["subtasks"][1:]:
        child.update(status="ACCEPTED", evidence="seen on 2026-12-20")
    rows = {r["id"]: r for r in roadmap.release_register(data)["entries"]}
    row = rows[item["id"]]
    assert row["need"] == "person" and row["pull_requests"] == [12, 765]
    assert row["flags"] == ["the next step is not written down", f"open parts: {item['subtasks'][0]['id']}"]
    assert rows[item["subtasks"][0]["id"]]["need"] == "work" and rows[item["subtasks"][1]["id"]]["need"] == "none"
    item["subtasks"][1].update(evidence="\u2014")
    assert "no evidence is written down" in {r["id"]: r for r in roadmap.release_register(data)["entries"]}[item["subtasks"][1]["id"]]["flags"]
    long = "a" * 900 + "newest"
    item.update(evidence=long)
    row = {r["id"]: r for r in roadmap.release_register(data)["entries"]}[item["id"]]
    assert row["evidence"].endswith("newest") and len(row["evidence"]) == 700 and row["evidence_length"] == 906


def test_view_counts_match_and_show_no_decision_of_a_machine(client):
    d = client.get(URL).json()
    assert d["total"] == len(d["entries"]) == sum(d["status_counts"].values()) == sum(d["need_counts"].values())
    assert d["need_counts"]["none"] == d["status_counts"].get("ACCEPTED", 0) and d["decided_here"] == 0
    assert all(e["decision"] is None for e in d["entries"]) and len(d["release"]) == 14 and d["deferred"]
    assert "does not change the tracker" in d["note"]


def test_a_decision_needs_a_reason_and_is_old_when_the_entry_changes(client, monkeypatch):
    e = entry(client, lambda x: x["need"] == "person" and x["evidence"])
    body = {"entry_id": e["id"], "decision": "accepted", "note": "Opened it on production, figures fit", "version": e["version"]}
    assert client.post(URL + "/decisions", json={**body, "note": "short"}).status_code == 422
    assert client.post(URL + "/decisions", json={**body, "note": " " * 20}).status_code == 422
    assert client.post(URL + "/decisions", json={**body, "version": "0" * 16}).status_code == 409
    assert client.post(URL + "/decisions", json={**body, "entry_id": "S99.9"}).status_code == 404
    assert client.post(URL + "/decisions", json={**body, "decision": "done"}).status_code == 422
    assert client.post(URL + "/decisions", json=body).status_code == 201
    now = entry(client, lambda x: x["id"] == e["id"])
    assert now["decision"]["decision"] == "accepted" and now["decision"]["decided_by"] == ADMIN["email"] and now["decision"]["entry_changed_since"] is False
    assert now["status"] == e["status"], "the tracker status stays"
    changed = json.loads(json.dumps(rr.register()))
    next(x for x in changed["entries"] if x["id"] == e["id"])["version"] = "f" * 16
    monkeypatch.setattr(rr, "register", lambda: changed)
    assert entry(client, lambda x: x["id"] == e["id"])["decision"]["entry_changed_since"] is True
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='release_register.decision' AND target_id=?", (e["id"],)).fetchone()[0] >= 1


def test_open_work_cannot_be_accepted_but_can_be_refused(client):
    e = entry(client, lambda x: x["need"] == "work")
    body = {"entry_id": e["id"], "note": "I looked at it, parts are missing", "version": e["version"]}
    assert client.post(URL + "/decisions", json={**body, "decision": "accepted"}).status_code == 409
    assert client.post(URL + "/decisions", json={**body, "decision": "not_accepted"}).status_code == 201


def test_exports_hold_all_entries_and_no_formula(client):
    e = entry(client, lambda x: x["need"] == "person" and x["evidence"])
    client.post(URL + "/decisions", json={"entry_id": e["id"], "decision": "not_accepted", "note": "=HYPERLINK(\"x\") is not run", "version": e["version"]})
    r = client.get(URL + "/export?format=csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert r.headers["content-disposition"].endswith('.csv"') and len(rows) == client.get(URL).json()["total"]
    mine = next(x for x in rows if x["ID"] == e["id"])
    assert mine["Reason"].startswith("'=") and mine["Decision of the Super Admin"] == "not accepted" and mine["Entry changed since"] == "no"
    assert next(x for x in rows if x["ID"] != e["id"])["Decision of the Super Admin"] == "none"
    assert client.get(URL + "/export?format=json").json()["total"] == len(rows)
    assert client.get(URL + "/export?format=xml").status_code == 422


def test_investigators_and_a_broken_copy(client, monkeypatch):
    app.dependency_overrides[get_current_user] = lambda: {**ADMIN, "id": "i", "role": "investigator"}
    assert client.get(URL).status_code == 403 and client.get(URL + "/export").status_code == 403
    assert client.post(URL + "/decisions", json={"entry_id": "S1.1", "decision": "accepted", "note": "x" * 12, "version": "0" * 16}).status_code == 403
    app.dependency_overrides[get_current_user] = lambda: ADMIN
    monkeypatch.setattr(rr, "register", lambda: (_ for _ in ()).throw(ValueError("x")))
    r = client.get(URL)
    assert r.status_code == 503 and "nothing is known" in r.json()["detail"]


def test_the_table_belongs_to_this_module_alone():
    """The release gate (S1.12.05) already has a table named release_decisions; sharing a name breaks both."""
    owners = [p.name for p in (ROOT / "backend" / "app").rglob("*.py") if "tracker_decisions" in p.read_text(encoding="utf-8")]
    assert owners == ["release_register.py"]
    with connect() as db:
        from app import release_gate
        release_gate.ensure_schema(db)
        rr.ensure_schema(db)
        assert db.execute("SELECT entry_id FROM tracker_decisions LIMIT 1").fetchall() is not None
