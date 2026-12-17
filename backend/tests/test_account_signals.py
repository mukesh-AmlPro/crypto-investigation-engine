"""S1.13.01: unusual sign-ins are recorded as signals (not verdicts) the user and Super Admin can review."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import account_signals as sig
from app.db import connect
from app.main import app
from conftest import login_with_csrf

PW = "StrongPassword123!"
CHROME_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"


def _session(db, user_id, ip, ua, *, created, active=True):
    db.execute("INSERT INTO auth_sessions (token_hash,user_id,expires_at,created_at,revoked_at,scope,ip,user_agent) "
               "VALUES (?,?,?,?,?,'full',?,?)",
               (f"h-{ip}-{ua[:5]}-{created}", user_id,
                (datetime.now(timezone.utc) + timedelta(hours=8 if active else -1)).isoformat(),
                created, None, ip, ua))


def test_network_and_device_families():
    assert sig.network_of("203.0.113.77") == "203.0.113.0/24"
    assert sig.network_of("2001:db8:1234:5678::1") == "2001:db8:1234::/48"
    assert sig.network_of("testclient") == "unknown"
    assert sig.device_of(CHROME_WIN) == "Chrome on Windows"
    assert sig.device_of(FIREFOX_LINUX) == "Firefox on Linux"
    assert sig.device_of("Mozilla/5.0 (Windows NT 10.0) AppleWebKit Chrome/131.0 Safari/537.36 Edg/131.0") == "Edge on Windows"


def test_first_sign_in_builds_a_baseline_without_signals(make_user):
    user = make_user("sig-1", "sig1@example.test", PW)
    with connect() as db:
        row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        assert sig.assess(db, row, "203.0.113.5", CHROME_WIN) == []


def test_known_device_and_network_raise_nothing_new_ones_do(make_user):
    user = make_user("sig-2", "sig2@example.test", PW)
    now = datetime.now(timezone.utc)
    with connect() as db:
        _session(db, user["id"], "203.0.113.5", CHROME_WIN, created=(now - timedelta(days=3)).isoformat(), active=False)
        row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        assert sig.assess(db, row, "203.0.113.99", CHROME_WIN, now) == []           # same /24, same family
        assert sig.assess(db, row, "198.51.100.7", FIREFOX_LINUX, now) == ["new_device", "new_network"]


def test_history_older_than_90_days_does_not_count(make_user):
    user = make_user("sig-3", "sig3@example.test", PW)
    now = datetime.now(timezone.utc)
    with connect() as db:
        _session(db, user["id"], "203.0.113.5", CHROME_WIN, created=(now - timedelta(days=120)).isoformat(), active=False)
        row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        assert sig.assess(db, row, "198.51.100.7", FIREFOX_LINUX, now) == []      # no recent baseline


def test_many_active_networks_and_recent_failures(make_user):
    from app import audit
    user = make_user("sig-4", "sig4@example.test", PW)
    now = datetime.now(timezone.utc)
    with connect() as db:
        _session(db, user["id"], "203.0.113.5", CHROME_WIN, created=(now - timedelta(hours=2)).isoformat())
        _session(db, user["id"], "198.51.100.7", CHROME_WIN, created=(now - timedelta(hours=1)).isoformat())
        for _ in range(3):
            audit.record(db, "auth.login", outcome="failure", target_type="account", target_id="SIG4@example.test")
        row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        signals = sig.assess(db, row, "192.0.2.10", CHROME_WIN, now)
    assert signals == ["new_network", "recent_failures", "many_networks"]


def test_sign_in_from_a_new_device_is_reported_listed_and_acknowledged(make_user):
    make_user("sig-5", "sig5@example.test", PW)
    first = TestClient(app, headers={"User-Agent": CHROME_WIN})
    assert login_with_csrf(first, {"email": "sig5@example.test", "password": PW}).json()["sign_in_alert"] is None
    second = TestClient(app, headers={"User-Agent": FIREFOX_LINUX})
    response = login_with_csrf(second, {"email": "sig5@example.test", "password": PW})
    assert response.status_code == 200
    assert response.json()["sign_in_alert"] == [sig.SIGNAL_TEXT["new_device"]]
    events = second.get("/api/v1/auth/security-events").json()["items"]
    assert len(events) == 1 and events[0]["signals"] == ["new_device"] and events[0]["device"] == "Firefox on Linux"
    assert "user_agent" not in events[0] and FIREFOX_LINUX not in str(events[0])
    with connect() as db:
        audit_row = db.execute("SELECT details_json FROM audit_log WHERE action='auth.suspicious_sign_in'").fetchone()
    assert '"new_device"' in audit_row[0]
    acknowledged = second.post(f"/api/v1/auth/security-events/{events[0]['id']}/acknowledge")
    assert acknowledged.status_code == 200
    assert second.post(f"/api/v1/auth/security-events/{events[0]['id']}/acknowledge").status_code == 404
    # A third sign-in from the now-known device raises nothing.
    third = TestClient(app, headers={"User-Agent": FIREFOX_LINUX})
    assert login_with_csrf(third, {"email": "sig5@example.test", "password": PW}).json()["sign_in_alert"] is None


def test_users_only_see_their_own_events_and_admin_sees_the_organisation(make_user):
    make_user("sig-6", "sig6@example.test", PW)
    make_user("sig-7", "sig7@example.test", PW)
    for ua in (CHROME_WIN, FIREFOX_LINUX):
        login_with_csrf(TestClient(app, headers={"User-Agent": ua}), {"email": "sig6@example.test", "password": PW})
    other = TestClient(app, headers={"User-Agent": CHROME_WIN})
    login_with_csrf(other, {"email": "sig7@example.test", "password": PW})
    assert other.get("/api/v1/auth/security-events").json()["items"] == []
    with connect() as db:
        event_id = db.execute("SELECT id FROM account_security_events").fetchone()[0]
    assert other.post(f"/api/v1/auth/security-events/{event_id}/acknowledge").status_code == 404
    admin_view = TestClient(app).get("/api/v1/auth/admin/security-events")  # default test user is a Super Admin
    assert admin_view.status_code == 200
    assert [e["email"] for e in admin_view.json()["items"]] == ["sig6@example.test"]
