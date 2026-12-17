import base64
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import backup_ops
from app.backup_crypto import BACKUP_KEY_ENV
from app.auth import require_recent_authentication
from app.main import app


@pytest.fixture(autouse=True)
def backup_encryption_key(monkeypatch):
    monkeypatch.setenv(BACKUP_KEY_ENV, base64.urlsafe_b64encode(b"0" * 32).decode("ascii"))


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    monkeypatch.setenv("AMLPRO_BACKUP_DIR", str(tmp_path / "backups"))
    app.dependency_overrides[require_recent_authentication] = lambda: True
    yield tmp_path / "backups"
    app.dependency_overrides.pop(require_recent_authentication, None)


def test_backup_drill_passes_and_keeps_live_data_untouched(folder):
    result = backup_ops.backup_and_drill()
    drill = result["drill"]
    assert drill["passed"] is True and drill["integrity"] == "ok" and drill["manifest_valid"]
    assert drill["rows"]["users"] >= 1
    assert json.loads((folder / backup_ops.DRILL_FILE).read_text())["backup"] == result["backup"]


def test_tampered_backup_fails_the_drill(folder):
    target = folder / backup_ops.backup_and_drill()["backup"]
    with open(target / "amlpro.sqlite3.enc", "ab") as fh:
        fh.write(b"tamper")
    assert backup_ops.restore_drill(target)["passed"] is False


def test_restore_drill_fails_closed_when_audit_chain_is_unavailable(folder, monkeypatch):
    target = folder / backup_ops.backup_and_drill()["backup"]

    def unavailable(_db):
        raise RuntimeError("audit verifier unavailable")

    monkeypatch.setattr(backup_ops.audit, "verify_chain", unavailable)
    result = backup_ops.restore_drill(target)
    assert result["audit_chain_valid"] is None
    assert result["passed"] is False
    assert any("audit chain check failed" in problem for problem in result["problems"])


def test_prune_keeps_the_newest(folder, monkeypatch):
    monkeypatch.setenv("AMLPRO_BACKUP_KEEP", "2")
    names = [backup_ops.backup_and_drill()["backup"] for _ in range(3)]
    assert [p.name for p in backup_ops.backups(folder)] == sorted(names, reverse=True)[:2]


def test_admin_routes_create_list_and_download(folder):
    client = TestClient(app)
    made = client.post("/api/v1/admin/backups").json()
    listed = client.get("/api/v1/admin/backups").json()
    assert listed["items"][0]["name"] == made["backup"] and listed["last_drill"]["passed"] is True
    r = client.get(f"/api/v1/admin/backups/{made['backup']}/download")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert f"{made['backup']}/amlpro.sqlite3.enc" in names and f"{made['backup']}/manifest.json" in names
    assert client.get("/api/v1/admin/backups/..%2Fsecrets/download").status_code == 404
    assert client.get("/api/v1/admin/backups/not-a-backup/download").status_code == 404


def test_prune_drops_oldest_until_backups_fit_the_space_limit(folder, monkeypatch):
    """S1.16 zero-spend: kept backups never exceed AMLPRO_BACKUP_MAX_TOTAL_BYTES; the newest is always kept."""
    monkeypatch.setenv("AMLPRO_BACKUP_KEEP", "7")
    first = backup_ops.backup_and_drill()["backup"]
    one = backup_ops.size_bytes(folder / first)
    monkeypatch.setenv("AMLPRO_BACKUP_MAX_TOTAL_BYTES", str(int(one * 2.5)))
    names = [first] + [backup_ops.backup_and_drill()["backup"] for _ in range(3)]
    kept = [p.name for p in backup_ops.backups(folder)]
    assert kept == sorted(names, reverse=True)[:len(kept)] and 1 <= len(kept) <= 2
    assert sum(backup_ops.size_bytes(p) for p in backup_ops.backups(folder)) <= int(one * 2.5) + one // 10


def test_backup_is_refused_before_writing_when_it_cannot_fit(folder, monkeypatch):
    backup_ops.backup_and_drill()
    monkeypatch.setenv("AMLPRO_BACKUP_MAX_TOTAL_BYTES", "1024")
    before = [p.name for p in backup_ops.backups(folder)]
    with pytest.raises(backup_ops.BackupSpaceLimit):
        backup_ops.backup_and_drill()
    assert [p.name for p in backup_ops.backups(folder)] == before  # existing backup kept, nothing new written
    response = TestClient(app).post("/api/v1/admin/backups")
    assert response.status_code == 507
    assert response.json()["detail"]["code"] == "backup_space_limit_reached"
    listing = TestClient(app).get("/api/v1/admin/backups").json()
    assert listing["space"]["limit_bytes"] == 1024 and listing["space"]["used_bytes"] > 1024
