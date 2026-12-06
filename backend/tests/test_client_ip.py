from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.request_context import client_ip


def req(peer, xff=None):
    headers = {"x-forwarded-for": xff} if xff is not None else {}
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers=headers)


def test_direct_public_peer_is_used_and_its_header_ignored():
    assert client_ip(req("1.1.1.9", "8.8.8.1")) == "1.1.1.9"


def test_behind_platform_proxy_the_appended_client_address_is_used():
    assert client_ip(req("10.0.0.5", "8.8.4.7")) == "8.8.4.7"
    assert client_ip(req("100.64.3.2", "8.8.4.7, 10.1.1.1")) == "8.8.4.7"


def test_client_cannot_spoof_by_prepending_addresses():
    # the client sent "1.2.3.4"; the proxy appended the real address on the right
    assert client_ip(req("10.0.0.5", "1.2.3.4, 8.8.4.7")) == "8.8.4.7"


def test_missing_or_malformed_header_falls_back_to_the_peer():
    assert client_ip(req("10.0.0.5")) == "10.0.0.5"
    assert client_ip(req("10.0.0.5", "garbage")) == "10.0.0.5"
    assert client_ip(SimpleNamespace(client=None, headers={})) == "unknown"


def test_one_users_lockout_does_not_lock_other_users_behind_the_same_proxy():
    """Regression: on Railway every request arrives from the proxy, so keying on the peer address locked
    every visitor after five failures by anyone."""
    from app.main import app
    client = TestClient(app, client=("10.0.0.5", 50000))
    attacker = {"X-Forwarded-For": "9.9.9.66"}
    for _ in range(6):
        client.post("/api/v1/auth/login", json={"email": "nobody@example.test", "password": "wrong-password-1"},
                    headers=attacker)
    locked = client.post("/api/v1/auth/login", json={"email": "other@example.test", "password": "wrong-password-1"},
                         headers=attacker)
    assert locked.status_code == 429  # the attacker's own address is locked
    other = client.post("/api/v1/auth/login", json={"email": "someone@example.test", "password": "wrong-password-1"},
                        headers={"X-Forwarded-For": "9.9.9.77"})
    assert other.status_code == 401  # a different visitor is not locked out
