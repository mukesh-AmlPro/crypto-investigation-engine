"""S8.12: chain of custody of a whole case. TEST FIXTURE cases."""
from app import case_custody
from app.db import connect
from test_case_bundle import MATE, _as, client  # noqa: F401


def new(api, title):
    return api.post("/api/v1/cases", json={"title": title}).json()["id"]


def get(api, cid, **q):
    r = api.get(f"/api/v1/cases/{cid}/custody", params=q)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_whole_way_of_the_evidence_is_listed(client, monkeypatch):  # noqa: F811
    cid, other = new(client, "Custody case"), new(client, "Another case")
    assert get(client, cid)["events"] == []
    f = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": ("chat.txt", b"send to me")}).json()["id"]
    client.post(f"/api/v1/cases/{other}/evidence/files", files={"file": ("other.txt", b"secret name")})
    base = f"/api/v1/cases/{cid}/evidence/files/{f}/"
    assert client.get(base + "mentions").status_code == client.get(base + "download").status_code == 200
    assert client.get(f"/api/v1/cases/{cid}/report?format=json").status_code == 200
    client.post(f"/api/v1/cases/{cid}/evidence", json={"evidence_type": "URL", "label": "site", "reference": "x.example", "created_by": "x"})
    with connect() as db:
        db.execute("UPDATE evidence_files SET sha256=? WHERE id=?", ("0" * 64, f))
        db.commit()
    assert client.get(base + "download").status_code == 409
    d = get(client, cid)
    kinds = [e["kind"] for e in d["events"]]
    assert kinds[:3] == ["received", "read", "left"] and kinds[-1] == "refused" and "left" in kinds[3:]
    assert d["events"][0]["file"] == "chat.txt" and d["events"][0]["details"]["sha256"] and all(e["audit_entry_hash"] and e["by"] for e in d["events"])
    assert "other.txt" not in str(d) and "x.example" not in str(d) and not d["truncated"]
    assert {c["kind"]: c["count"] for c in d["counts"]}["refused"] == 1 and sum(c["count"] for c in d["counts"]) == len(d["events"])
    assert get(client, cid, limit=2)["truncated"] is True
    _as(monkeypatch, MATE)
    assert client.get(f"/api/v1/cases/{cid}/custody").status_code in (403, 404)


def test_every_listed_action_is_really_written_somewhere():
    from pathlib import Path
    code = "\n".join(p.read_text(encoding="utf-8") for p in Path(case_custody.__file__).parent.rglob("*.py") if p.name != "case_custody.py")
    assert [a for a in case_custody.ACTIONS if f'"{a}"' not in code and f'"{a.removeprefix("case.")}"' not in code and f"'{a.removeprefix('case.')}'" not in code] == []
