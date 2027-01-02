"""Exhaustive role check: exactly these operations are Super Admin only.

Every API operation is called as an authenticated Investigator. The set answering 403 must equal
SUPER_ADMIN_ONLY, so a new admin endpoint must be listed deliberately and an admin endpoint that
loses its role check fails this test. Live provider routes are skipped (they are not role-gated).
"""
import re

from fastapi.testclient import TestClient

from app.auth import get_current_user, require_recent_authentication
from app.main import app

SUPER_ADMIN_ONLY = {
    "DELETE /api/v1/admin/providers/{key}", "GET /api/v1/admin/providers", "PUT /api/v1/admin/providers/{key}",
    "GET /api/v1/admin/overview", "GET /api/v1/admin/workload", "GET /api/v1/admin/case-throughput", "GET /api/v1/admin/support", "GET /api/v1/admin/command-centre", "GET /api/v1/admin/scam-reports/corrections", "POST /api/v1/admin/scam-reports/corrections/{ref}/review", "GET /api/v1/admin/evidence-retention", "GET /api/v1/admin/seats", "PUT /api/v1/admin/seats", "GET /api/v1/admin/entitlements/users/{user_id}/change", "POST /api/v1/admin/support/{request_id}/answer", "POST /api/v1/admin/support/{request_id}/close", "GET /api/v1/admin/monthly-statement", "GET /api/v1/admin/designation-lead-times", "GET /api/v1/admin/provider-limits", "GET /api/v1/admin/ai-feedback", "GET /api/v1/admin/alert-latency", "GET /api/v1/admin/attribution-corrections", "GET /api/v1/admin/datasets/bitcoinheist", "GET /api/v1/admin/datasets/graphsense", "GET /api/v1/admin/datasets/ransomwhere", "POST /api/v1/admin/datasets/ransomwhere/import", "POST /api/v1/admin/datasets/graphsense/import", "POST /api/v1/admin/datasets/bitcoinheist/import", "POST /api/v1/admin/datasets/bitcoinheist/import-observed", "GET /api/v1/admin/datasets/bitcoinheist/observed", "POST /api/v1/admin/report-signing/rotate", "GET /api/v1/admin/sanctions/uk", "POST /api/v1/admin/sanctions/uk/update", "GET /api/v1/admin/capacity-limits", "GET /api/v1/admin/quality/alert-outcomes", "POST /api/v1/admin/status-incidents", "POST /api/v1/admin/status-incidents/{iid}/updates", "POST /api/v1/admin/attribution-corrections/{ref}/review", "GET /api/v1/admin/settings", "PUT /api/v1/admin/settings",
    "PUT /api/v1/admin/features/{module}",
    "GET /api/v1/admin/scam-reports", "GET /api/v1/admin/scam-reports/connections", "POST /api/v1/admin/scam-reports/{report_id}/review",
    "GET /api/v1/audit/checkpoints", "POST /api/v1/audit/checkpoints", "GET /api/v1/audit/events", "GET /api/v1/audit/verify",
    "GET /api/v1/auth/users", "POST /api/v1/auth/users", "PATCH /api/v1/auth/users/{user_id}",
    "POST /api/v1/auth/users/{user_id}/mfa/reset", "POST /api/v1/auth/users/{user_id}/password/reset", "POST /api/v1/auth/email/test", "GET /api/v1/auth/signups", "POST /api/v1/auth/signups/{user_id}/approve", "POST /api/v1/auth/signups/{user_id}/reject", "POST /api/v1/auth/users/{user_id}/sessions/revoke",
    # Organisation-wide unusual sign-in signals (roadmap S1.13.01).
    "GET /api/v1/auth/admin/security-events",
    "DELETE /api/v1/cases/{case_id}/evidence/files/{file_id}",
    "PATCH /api/v1/cases/{case_id}/legal-hold", "POST /api/v1/cases/{case_id}/deletion-request",
    "PATCH /api/v1/workspace/investigations/{iid}/legal-hold",
    "PATCH /api/v1/cases/{case_id}/evidence/files/{file_id}/legal-hold",
    "POST /api/v1/chains/health/check", "POST /api/v1/intel/sanctions/update",
    "POST /api/v1/labels/import", "GET /api/v1/labels/review-queue", "POST /api/v1/labels/records/{label_id}/review",
    # Attribution dispute intake: only Super Admins may review submitted corrections.
    "POST /api/v1/labels/disputes/{dispute_id}/review", "GET /api/v1/labels/disputes/{dispute_id}/affected",
    "POST /api/v1/labels/disputes/{dispute_id}/appeals/review",
    # Commercial entitlements administration (workspace PR #133); checked only when the routes exist.
    "GET /api/v1/admin/entitlements", "PUT /api/v1/admin/entitlements/users/{user_id}", "PUT /api/v1/admin/entitlements/{plan}", "PUT /api/v1/admin/entitlements/reports/{kind}/{holder}",
    # Private development progress dashboard (PR #233).
    "GET /api/v1/admin/development-progress", "GET /api/v1/admin/development-progress/view",
    # Release readiness and acceptance (S12.16): the tracker copy, its export and the decisions of the Super Admin.
    "GET /api/v1/admin/release-register", "GET /api/v1/admin/release-register/export", "POST /api/v1/admin/release-register/decisions",
    # Organisation blacklist / whitelist (BlockSec comparison item 7).
    "POST /api/v1/org-lists", "POST /api/v1/org-lists/bulk", "DELETE /api/v1/org-lists/{entry_id}",
    # Configurable risk rules (BlockSec comparison phase 2).
    "POST /api/v1/risk-rules", "PUT /api/v1/workspace/policy", "POST /api/v1/intel/sharing/groups", "POST /api/v1/intel/attribution-packs", "POST /api/v1/risk-models/decisions", "POST /api/v1/admin/datasets/mbal/upload-chunk", "POST /api/v1/admin/datasets/mbal/fetch-kaggle", "GET /api/v1/admin/datasets/mbal/preview", "DELETE /api/v1/admin/datasets/mbal/staged", "POST /api/v1/admin/datasets/mbal/import", "GET /api/v1/admin/datasets/mbal/import-status", "POST /api/v1/admin/datasets/mbal/verify", "POST /api/v1/admin/datasets/mbal/finalize", "GET /api/v1/admin/database-intelligence", "GET /api/v1/admin/central-intel/overview", "POST /api/v1/admin/central-intel/recount", "GET /api/v1/admin/central-intel/search", "GET /api/v1/admin/central-intel/entities", "GET /api/v1/admin/central-intel/categories", "GET /api/v1/admin/central-intel/sanctions", "GET /api/v1/admin/central-intel/coverage", "GET /api/v1/admin/central-intel/tiers", "GET /api/v1/admin/central-intel/sources", "GET /api/v1/admin/central-intel/imports", "GET /api/v1/admin/central-intel/quarantine", "GET /api/v1/admin/central-intel/quality", "GET /api/v1/admin/central-intel/backup", "PUT /api/v1/risk-rules/{rule_id}", "DELETE /api/v1/risk-rules/{rule_id}", "POST /api/v1/risk-rules/backtest",
    # Backups, restore drill and download (roadmap S1.7).
    "GET /api/v1/admin/backups", "POST /api/v1/admin/backups", "GET /api/v1/admin/backups/{name}/download",
}
INVESTIGATOR = {"id": "inv-rbac", "email": "inv-rbac@example.test", "display_name": "Inv", "role": "investigator",
                "tenant_id": "default", "is_active": True, "created_at": "2026-01-01T00:00:00+00:00"}
LIVE_PROVIDER = re.compile(r"/(balance|history|tx|transaction|trace|profile|approvals|safe)/|/address/")


def test_super_admin_only_operations_are_exactly_the_pinned_set(monkeypatch):
    monkeypatch.setenv("AMLPRO_CHAIN_TIMEOUT_SECONDS", "0.5")
    app.dependency_overrides[get_current_user] = lambda: INVESTIGATOR
    app.dependency_overrides[require_recent_authentication] = lambda: True
    client = TestClient(app, raise_server_exceptions=False)
    denied, checked, present = set(), 0, set()
    for path, ops in app.openapi()["paths"].items():
        if path.startswith("/api/v1/test-"):
            continue
        for method in ops:
            name = f"{method.upper()} {path}"
            present.add(name)
            if name in SUPER_ADMIN_ONLY or not LIVE_PROVIDER.search(path):
                checked += 1
                if client.request(method.upper(), re.sub(r"\{[^}]+\}", "x0", path), json={}).status_code == 403:
                    denied.add(name)
    assert checked > 80
    assert denied - SUPER_ADMIN_ONLY == set(), f"unexpected 403 for investigators: {denied - SUPER_ADMIN_ONLY}"
    pinned = SUPER_ADMIN_ONLY & present
    assert len(pinned) >= 24
    assert pinned - denied == set(), f"admin-only operations reachable by investigators: {pinned - denied}"
