"""S8.17.05 evidence redaction preview (synthetic TEST FIXTURE text)."""
from app.redaction import PREVIEW_BYTES, redact
from test_case_management import client  # noqa: F401  (fixture)

TEXT = ("Victim email victim@example.test phone 9876543210 card 4111 1111 1111 1111 "
        "sent to bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq password: hunter2secret")


def test_redact_keeps_addresses_and_masks_identifiers():
    out, summary = redact(TEXT)
    assert "victim@example.test" not in out and "9876543210" not in out and "4111" not in out and "hunter2secret" not in out
    assert "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq" in out
    assert {x["kind"] for x in summary} >= {"e-mail", "phone", "card number", "password"}


def test_preview_route_leaves_original_unchanged(client):
    cid = client.post("/api/v1/cases", json={"title": "Redaction case"}).json()["id"]
    f = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": ("chat.txt", TEXT.encode(), "text/plain")}).json()
    p = client.get(f"/api/v1/cases/{cid}/evidence/files/{f['id']}/redaction-preview").json()
    assert "[REDACTED e-mail]" in p["redacted_text"] and "Preview only" in p["note"]
    original = client.get(f"/api/v1/cases/{cid}/evidence/files/{f['id']}/download").content
    assert original == TEXT.encode()
    img = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": ("x.bin", b"\x00\x01binary", "application/octet-stream")})
    if img.status_code == 201:
        assert client.get(f"/api/v1/cases/{cid}/evidence/files/{img.json()['id']}/redaction-preview").status_code == 415


def test_large_preview_is_explicitly_partial_and_never_shareable(client):
    cid = client.post("/api/v1/cases", json={"title": "Large redaction case"}).json()["id"]
    body = b"safe prefix " + b"x" * PREVIEW_BYTES + b" victim@example.test"
    uploaded = client.post(f"/api/v1/cases/{cid}/evidence/files",
                           files={"file": ("large.txt", body, "text/plain")})
    assert uploaded.status_code == 201
    file_id = uploaded.json()["id"]
    response = client.get(f"/api/v1/cases/{cid}/evidence/files/{file_id}/redaction-preview")
    assert response.status_code == 200
    assert response.json()["truncated"] is True
    assert response.json()["shareable"] is False


def test_redacted_copy_is_new_evidence_and_original_is_unchanged(client):
    cid = client.post("/api/v1/cases", json={"title": "Redacted copy case"}).json()["id"]
    f = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": ("chat.txt", TEXT.encode(), "text/plain")}).json()
    r = client.post(f"/api/v1/cases/{cid}/evidence/files/{f['id']}/redacted-copy")
    assert r.status_code == 201, r.text
    copy = r.json()
    assert copy["id"] != f["id"] and copy["original_filename"] == "chat.redacted.txt"
    assert copy["source_file_id"] == f["id"] and copy["source_sha256"] == f["sha256"]
    assert {x["kind"] for x in copy["redactions"]} >= {"e-mail", "phone", "card number", "password"}
    body = client.get(f"/api/v1/cases/{cid}/evidence/files/{copy['id']}/download").content.decode()
    assert "victim@example.test" not in body and "hunter2secret" not in body and "[REDACTED e-mail]" in body
    assert "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq" in body
    import hashlib
    assert copy["sha256"] == hashlib.sha256(body.encode()).hexdigest()
    assert client.get(f"/api/v1/cases/{cid}/evidence/files/{f['id']}/download").content == TEXT.encode()
    assert client.get(f"/api/v1/cases/{cid}/evidence/files/{f['id']}/verify").json()["intact"] is True
    names = [x["original_filename"] for x in client.get(f"/api/v1/cases/{cid}/evidence/files").json()["items"]]
    assert names == ["chat.txt", "chat.redacted.txt"]
    custody = client.get(f"/api/v1/cases/{cid}/evidence/files/{copy['id']}/custody").json()
    made = [e for e in custody["events"] if e["action"] == "case.evidence_file_redacted_copy"]
    assert made and made[0]["details"]["source_file_id"] == f["id"] and made[0]["details"]["source_sha256"] == f["sha256"]


def test_redacted_copy_refusals(client):
    cid = client.post("/api/v1/cases", json={"title": "Redacted copy refusals"}).json()["id"]
    clean = client.post(f"/api/v1/cases/{cid}/evidence/files",
                        files={"file": ("clean.txt", b"only bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq here", "text/plain")}).json()
    r = client.post(f"/api/v1/cases/{cid}/evidence/files/{clean['id']}/redacted-copy")
    assert r.status_code == 409 and "Nothing was found" in r.json()["detail"]
    bad = client.post(f"/api/v1/cases/{cid}/evidence/files",
                      files={"file": ("latin.txt", b"caf\xe9 victim@example.test", "text/plain")})
    if bad.status_code == 201:
        assert client.post(f"/api/v1/cases/{cid}/evidence/files/{bad.json()['id']}/redacted-copy").status_code == 422
    assert client.post(f"/api/v1/cases/{cid}/evidence/files/missing/redacted-copy").status_code == 404
    assert client.post(f"/api/v1/cases/other-case/evidence/files/{clean['id']}/redacted-copy").status_code == 404
    count = len(client.get(f"/api/v1/cases/{cid}/evidence/files").json()["items"])
    assert count == (2 if bad.status_code == 201 else 1)  # no copy was stored
