"""Phase B A21: recorded URL trust/egress and tenancy policies, enforced by regression tests (TEST DATA)."""
import pathlib
import re
import uuid

import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.db import connect
from app.main import app

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOST_RE = re.compile(r"https?://([A-Za-z0-9.-]+)")


def _listed_hosts() -> set[str]:
    lines = (ROOT / "docs" / "EGRESS_HOSTS.txt").read_text(encoding="utf-8").splitlines()
    return {line.strip().lower() for line in lines if line.strip() and not line.startswith("#")}


def _source_hosts() -> dict[str, str]:
    found = {}
    for path in sorted((ROOT / "backend" / "app").rglob("*.py")):
        for host in HOST_RE.findall(path.read_text(encoding="utf-8")):
            host = host.strip(".").lower()
            if "." in host:
                found.setdefault(host, str(path.relative_to(ROOT)))
    return found


def test_every_external_host_in_backend_code_is_on_the_reviewed_list():
    listed, used = _listed_hosts(), _source_hosts()
    missing = {h: f for h, f in used.items() if h not in listed}
    assert not missing, ("Add these hosts to docs/EGRESS_HOSTS.txt after reviewing the provider and its terms "
                         f"(docs/DATA_SOURCES.md): {missing}")


def test_reviewed_list_has_no_stale_entries():
    stale = _listed_hosts() - set(_source_hosts())
    assert not stale, f"Remove hosts no longer referenced by backend code from docs/EGRESS_HOSTS.txt: {sorted(stale)}"


def test_policy_record_documents_each_boundary():
    text = (ROOT / "docs" / "SECURITY_BOUNDARIES.md").read_text(encoding="utf-8")
    for heading in ("## Outbound requests (egress)", "## User-supplied URLs", "## Tenancy", "## Roles and sessions",
                    "## Rate limiting across workers", "## Alert deduplication", "## Enterprise identity"):
        assert heading in text, heading


@pytest.mark.parametrize("host, private", [("127.0.0.1", True), ("169.254.169.254", True), ("10.0.0.5", True), ("localhost", True),
                                           ("::1", True), ("::ffff:192.168.1.1", True), ("node.internal", True), ("metadata", True),
                                           ("ethereum-rpc.publicnode.com", False), ("8.8.8.8", False)])
def test_operator_provider_urls_refuse_private_hosts(host, private):
    from app.provider_config import private_url_host
    assert private_url_host(host) is private


# ---------------------------------------------------------------------------------------------- tenancy
OTHER_ADMIN = {"id": "sb-admin-b", "email": "admin-b@example.test", "role": "super_admin", "tenant_id": "tenant-b", "is_active": True}
OWNER_A = {"id": "sb-owner-a", "email": "owner-a@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


@pytest.fixture()
def as_user():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    with connect() as db:
        for u in (OTHER_ADMIN, OWNER_A):
            db.execute("INSERT OR IGNORE INTO users (id,email,display_name,password_salt,password_hash,role,is_active,created_at,updated_at,tenant_id) "
                       "VALUES (?,?,?,'x','x',?,1,'2026','2026',?)", (u["id"], u["email"], u["id"], u["role"], u["tenant_id"]))
    state = {"user": OWNER_A}
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    try:
        yield TestClient(app), state
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous


def test_super_admin_cannot_reach_another_tenants_case_or_investigation(as_user):
    client, state = as_user
    inv = client.post("/api/v1/workspace/investigations", json={"title": "Tenant A graph", "network": "ethereum",
                                                                "address": "0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed"})
    assert inv.status_code in (200, 201), inv.text
    case_a = client.post("/api/v1/cases", json={"title": "Tenant A case"}).json()
    state["user"] = OTHER_ADMIN
    assert client.get(f"/api/v1/cases/{case_a['id']}").status_code == 404
    case_b = client.post("/api/v1/cases", json={"title": "Tenant B case"}).json()
    r = client.post(f"/api/v1/cases/{case_b['id']}/links", json={"kind": "investigation", "reference": inv.json()["id"]})
    assert r.status_code == 404, r.text
    with connect() as db:
        assert db.execute("SELECT case_id FROM investigations WHERE id=?", (inv.json()["id"],)).fetchone()["case_id"] is None


def test_evm_address_detection_lists_ethereum_first():
    # Production 2026-12-11: a 0x address opened the canvas on NEAR (ETH-implicit accounts share the format).
    from fastapi.testclient import TestClient as _Client
    ids = [c["id"] for c in _Client(app).get("/api/v1/chains/detect/0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045").json()["candidates"]]
    assert ids[0] == "ethereum"
    assert ids.index("near") > ids.index("polygon")


@pytest.mark.parametrize("network, value, ok", [
    ("ethereum", "undefined", False), ("ethereum", "0x" + "ab" * 32, True), ("ethereum", "ab" * 32, False),
    ("bitcoin", "f4184fc596403b9d638783cf57adfe4c75c605f6356fbc91338530e9831e9e16", True), ("bitcoin", "undefined", False),
    ("solana", "5" * 88, True), ("bitcoin", "has spaces in it and more text", False),
])
def test_transaction_hash_shape_is_checked_before_provider_calls(network, value, ok):
    from app.intel.routes import tx_hash_format_ok
    assert tx_hash_format_ok(network, value) is ok


def test_malformed_transaction_hash_answers_422():
    from fastapi.testclient import TestClient as _Client
    r = _Client(app).get("/api/v1/intel/tx/ethereum/undefined1")
    assert r.status_code == 422
