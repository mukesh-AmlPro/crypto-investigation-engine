"""J07: daily report and change alerts are read-only, redacted, sent once and on time."""
import datetime as dt

from jarvis import reports


def status(prod="ok", failed=0, blocked=()):
    checks = {"success": 6}
    if failed:
        checks["failure"] = failed
    return {"generated_at": "2026-12-11T15:00:00+00:00",
            "roadmap": {"status": "ok", "updated": "2026-12-11", "overall": 71,
                        "sections": [{"id": "S1", "name": "Security", "percent": 80, "blocked": []}], "waiting_on_owner": list(blocked)},
            "github": {"status": "ok", "open_pull_requests": [], "main": {"commit": "abc1234", "message": "msg ghp_" + "a" * 36, "checks": checks}},
            "production": {"status": prod, "http": 200 if prod == "ok" else 503},
            "repository": {"status": "ok", "branch": "main", "last_commit": "abc", "uncommitted_files": 0},
            "pc": {"status": "unknown"}, "next_action": "Owner: back up"}


def test_report_contents_and_redaction(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_HOME", str(tmp_path))
    text = reports.render(status(blocked=["S8.5 STR"]))
    assert "**Overall: 71%**" in text and "S8.5 STR" in text and "Owner: back up" in text
    assert "ghp_" + "a" * 36 not in text
    path = reports.write(status())
    assert path.name == "2026-12-11.md" and path.parent == tmp_path / "reports"


def test_alerts_only_on_changes():
    assert reports.events(None, status(prod="degraded")) == []  # first look raises nothing
    down = reports.events(status(), status(prod="degraded"))
    assert len(down) == 1 and "वेबसाइट" in down[0]
    assert reports.events(status(prod="degraded"), status(prod="degraded")) == []
    assert "फिर से ठीक" in reports.events(status(prod="degraded"), status())[0]
    assert "फ़ेल" in reports.events(status(), status(failed=2))[0]
    assert "पास" in reports.events(status(failed=2), status())[0]
    assert "S10.3" in reports.events(status(), status(blocked=["S10.3 Person OSINT"]))[0]


def test_daily_report_once_after_the_set_time(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_HOME", str(tmp_path))
    monkeypatch.setenv("JARVIS_REPORT_TIME", "21:00")
    sent, now = [], [dt.datetime(2026, 12, 11, 20, 59)]
    r = reports.Reporter(send=sent.append, status=status, clock=lambda: now[0])
    r.tick()
    assert not sent and not (tmp_path / "reports").exists()
    now[0] = dt.datetime(2026, 12, 11, 21, 1)
    r.tick(); r.tick()
    assert len(sent) == 1 and sent[0].startswith("📋") and len(list((tmp_path / "reports").iterdir())) == 1
    now[0] = dt.datetime(2026, 12, 12, 21, 5)
    r.tick()
    assert len(sent) == 2


def test_bad_report_time_falls_back(monkeypatch):
    monkeypatch.setenv("JARVIS_REPORT_TIME", "25:99")
    assert reports.report_time() == (21, 0)
