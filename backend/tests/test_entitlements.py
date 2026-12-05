"""Monthly SaaS search quota tests."""
import pytest
from fastapi import HTTPException

from app.entitlements import finish, reserve, snapshot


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
