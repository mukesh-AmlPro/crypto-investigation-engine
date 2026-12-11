"""Monthly SaaS search quota tests."""
import pytest
from concurrent.futures import ThreadPoolExecutor
from fastapi import HTTPException

from app.entitlements import (PlanLimits, UserPlan, assign_user_plan, finish, reserve, snapshot, update_plan)
from app.db import connect


def test_wallet_quota_is_enforced_and_failed_provider_call_is_released(monkeypatch, make_user):
    monkeypatch.setenv("AMLPRO_FREE_WALLET_SEARCHES", "1")
    monkeypatch.setenv("AMLPRO_FREE_TRANSACTION_SEARCHES", "2")
    user = make_user("quota-user", "quota@example.test", "StrongPassword123!")
    reservation = reserve(user, "wallet_searches")
    with pytest.raises(HTTPException) as exc:
        reserve(user, "wallet_searches")
    assert exc.value.status_code == 429
    assert exc.value.detail["code"] == "monthly_search_limit_reached"

    finish(reservation, success=False)
    retry = reserve(user, "wallet_searches")
    finish(retry, success=True)
    with pytest.raises(HTTPException):
        reserve(user, "wallet_searches")


def test_wallet_and_transaction_quotas_are_independent(monkeypatch, make_user):
    monkeypatch.setenv("AMLPRO_FREE_WALLET_SEARCHES", "1")
    monkeypatch.setenv("AMLPRO_FREE_TRANSACTION_SEARCHES", "2")
    user = make_user("quota-user-2", "quota2@example.test", "StrongPassword123!")
    wallet = reserve(user, "wallet_searches")
    tx1 = reserve(user, "transaction_searches")
    tx2 = reserve(user, "transaction_searches")
    finish(wallet, True)
    finish(tx1, True)
    finish(tx2, True)
    usage = snapshot(user)["usage"]
    assert usage["wallet_searches"]["used"] == 1
    assert usage["transaction_searches"]["used"] == 2
    assert usage["wallet_searches"]["remaining"] == 0
    assert usage["transaction_searches"]["remaining"] == 0
    assert usage["wallet_searches"]["used"] + usage["wallet_searches"]["reserved"] <= usage["wallet_searches"]["limit"]


def test_admin_plan_changes_are_tenant_scoped_and_audited(make_user):
    other_tenant_user = make_user("other-tenant-user", "other@example.test",
                                  "StrongPassword123!", tenant_id="tenant-b")
    same_tenant_user = make_user("same-tenant-user", "same@example.test",
                                 "StrongPassword123!", tenant_id="default")
    admin = {"id": "admin-1", "email": "admin@example.test", "role": "super_admin",
             "tenant_id": "default", "is_active": True}

    with pytest.raises(HTTPException) as exc:
        assign_user_plan(other_tenant_user["id"], UserPlan(plan="pro"), admin, True)
    assert exc.value.status_code == 404

    with pytest.raises(HTTPException) as admin_exc:
        assign_user_plan("admin-1", UserPlan(plan="pro"), admin, True)
    assert admin_exc.value.status_code == 404

    assigned = assign_user_plan(same_tenant_user["id"], UserPlan(plan="business"), admin, True)
    assert assigned["plan"] == "business"
    user_snapshot = snapshot(same_tenant_user)
    assert user_snapshot["plan"] == "business"
    assert "Business plan assigned" in user_snapshot["message"]

    changed = update_plan("pro", PlanLimits(wallet_searches=750, transaction_searches=1500), admin, True)
    assert changed["wallet_searches"] == 750
    with connect() as db:
        events = [r["action"] for r in db.execute(
            "SELECT action FROM audit_log WHERE action IN "
            "('entitlements.user_plan_assigned','entitlements.plan_updated') ORDER BY seq")]
    assert events == ["entitlements.user_plan_assigned", "entitlements.plan_updated"]


def test_quota_reservations_are_atomic_under_concurrency(monkeypatch, make_user):
    monkeypatch.setenv("AMLPRO_FREE_WALLET_SEARCHES", "3")
    user = make_user("concurrent-quota-user", "concurrent@example.test", "StrongPassword123!")

    def attempt():
        try:
            return reserve(user, "wallet_searches")
        except HTTPException as exc:
            assert exc.status_code == 429
            return None

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda _: attempt(), range(12)))
    reservations = [value for value in results if value]
    assert len(reservations) == 3
    assert snapshot(user)["usage"]["wallet_searches"]["reserved"] == 3
    for reservation in reservations:
        finish(reservation, False)
    assert snapshot(user)["usage"]["wallet_searches"]["remaining"] == 3


def test_quota_usage_is_isolated_by_tenant(make_user):
    user = make_user("tenant-quota-user", "tenant-quota@example.test", "StrongPassword123!")
    with connect() as db:
        from app.entitlements import ensure_schema, period_key
        ensure_schema(db)
        db.execute(
            "INSERT INTO search_usage(user_id,tenant_id,period,metric,reservation_id,status,created_at) "
            "VALUES(?,?,?,?,?,'consumed','2026-01-01')",
            (user["id"], "tenant-other", period_key(), "wallet_searches", "other-tenant-reservation"),
        )
    assert snapshot(user)["usage"]["wallet_searches"]["used"] == 0


def test_quota_period_rollover_starts_a_fresh_allowance(monkeypatch, make_user):
    user = make_user("period-quota-user", "period-quota@example.test", "StrongPassword123!")
    monkeypatch.setattr("app.entitlements.period_key", lambda: "2026-12")
    december = reserve(user, "wallet_searches")
    finish(december, True)
    assert snapshot(user)["usage"]["wallet_searches"]["used"] == 1

    monkeypatch.setattr("app.entitlements.period_key", lambda: "2027-01")
    january = snapshot(user)["usage"]["wallet_searches"]
    assert january["used"] == 0
    assert january["remaining"] == january["limit"]


def test_super_admin_is_recorded_but_never_blocked(monkeypatch, make_user):
    # Production 2026-12-11: the owner hit the Free limit (10 wallet searches) and the whole tool returned 429.
    monkeypatch.setenv("AMLPRO_FREE_WALLET_SEARCHES", "1")
    user = make_user("quota-admin", "quota-admin@example.test", "StrongPassword123!")
    admin = {**user, "role": "super_admin"}
    for _ in range(3):
        finish(reserve(admin, "wallet_searches"), success=True)
    snap = snapshot(admin)
    assert snap["unlimited"] is True and snap["usage"]["wallet_searches"]["used"] == 3
    assert snap["usage"]["wallet_searches"]["remaining"] is None
