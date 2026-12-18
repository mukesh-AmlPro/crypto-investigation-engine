"""S9.14 report quality review checklist."""
from test_case_management import client  # noqa: F401  (fixture)


def test_checklist_flags_gaps_then_improves(client):
    cid = client.post("/api/v1/cases", json={"title": "Quality case"}).json()["id"]
    r = client.get(f"/api/v1/cases/{cid}/quality-review").json()
    by = {c["check"]: c for c in r["checks"]}
    assert r["overall"] == "fail" and by["evidence"]["status"] == "fail" and by["subject"]["status"] == "warn"
    assert client.post(f"/api/v1/cases/{cid}/findings", json={"body": "Contact me at victim@example.test", "kind": "conclusion"}).status_code == 201
    by = {c["check"]: c for c in client.get(f"/api/v1/cases/{cid}/quality-review").json()["checks"]}
    assert by["sensitive_text"]["status"] == "warn" and by["conclusions_backed"]["status"] == "warn"
    client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": ("tx.txt", b"tx 0xabc", "text/plain")})
    by = {c["check"]: c for c in client.get(f"/api/v1/cases/{cid}/quality-review").json()["checks"]}
    assert by["evidence"]["status"] == "pass" and by["file_integrity"]["status"] == "pass"
