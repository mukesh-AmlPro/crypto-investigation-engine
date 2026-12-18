"""S8.14 evidence manifest with selective disclosure and a verifiable signature."""
import hashlib

from test_case_management import client  # noqa: F401  (fixture)


def test_manifest_lists_only_selected_files_and_verifies(client):
    cid = client.post("/api/v1/cases", json={"title": "Manifest case"}).json()["id"]
    a = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": ("victim-statement.txt", b"statement", "text/plain")}).json()
    client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": ("internal.txt", b"internal", "text/plain")})
    m = client.post(f"/api/v1/cases/{cid}/evidence/manifest", json={"file_ids": [a["id"]], "withhold_names": True}).json()
    assert [f["name"] for f in m["files"]] == ["item-1"] and m["files"][0]["sha256"] == hashlib.sha256(b"statement").hexdigest()
    assert "internal" not in str(m) and "victim-statement" not in str(m)
    assert m["signature"]["status"] == "signed"
    v = client.post("/api/v1/public/report-verify", json=m["signature"]).json()
    assert v["valid"] and v["issued_record"]
    assert client.post(f"/api/v1/cases/{cid}/evidence/manifest", json={"file_ids": ["nope"]}).status_code == 404
