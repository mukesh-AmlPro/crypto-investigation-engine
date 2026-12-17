import asyncio

from app.chains import health


def test_interval_defaults_and_env(monkeypatch):
    monkeypatch.delenv("AMLPRO_HEALTH_INTERVAL_HOURS", raising=False)
    assert health.interval_hours() == 6
    monkeypatch.setenv("AMLPRO_HEALTH_INTERVAL_HOURS", "0")
    assert health.interval_hours() == 0
    monkeypatch.setenv("AMLPRO_HEALTH_INTERVAL_HOURS", "x")
    assert health.interval_hours() == 6


def test_disabled_loop_returns_immediately(monkeypatch):
    monkeypatch.setenv("AMLPRO_HEALTH_INTERVAL_HOURS", "0")
    asyncio.run(asyncio.wait_for(health.background_loop(first_delay=0), 1))


def _run_one_pass(monkeypatch, age):
    calls = []

    async def fake_check_all(**kwargs):
        calls.append(1)
        return []

    async def fake_sleep(seconds):
        if seconds > 0:
            raise asyncio.CancelledError

    monkeypatch.setenv("AMLPRO_HEALTH_INTERVAL_HOURS", "6")
    monkeypatch.setattr(health, "check_all", fake_check_all)
    monkeypatch.setattr(health, "_latest_check_age_hours", lambda: age)
    # Keep this scheduler decision test independent from the user's database.
    monkeypatch.setattr(health, "_offline_due", lambda: [])
    monkeypatch.setattr(health, "record_job_run", lambda **kwargs: None)
    monkeypatch.setattr(health.asyncio, "sleep", fake_sleep)
    try:
        asyncio.run(health.background_loop(first_delay=0))
    except asyncio.CancelledError:
        pass
    return calls


def test_loop_checks_when_never_checked_or_stale(monkeypatch):
    assert _run_one_pass(monkeypatch, None) == [1]
    assert _run_one_pass(monkeypatch, 7.0) == [1]


def test_loop_skips_recent_results(monkeypatch):
    assert _run_one_pass(monkeypatch, 1.0) == []


def test_run_check_job_passes_scheduler_options_as_keywords(monkeypatch):
    received = {}

    async def fake_check_all(**kwargs):
        received.update(kwargs)
        return []

    monkeypatch.setattr(health, "check_all", fake_check_all)
    monkeypatch.setattr(health, "record_job_run", lambda **kwargs: None)

    asyncio.run(health.run_check_job("admin_manual", ["bitcoin"], retry_offline=True, retry_delay=0))

    assert received == {"networks": ["bitcoin"], "retry_offline": True, "retry_delay": 0}



def test_loop_rechecks_due_offline_results_via_wrapper(monkeypatch):
    calls = []

    async def fake_check_all(**kwargs):
        calls.append(kwargs)
        return []

    async def fake_sleep(seconds):
        if seconds > 0:
            raise asyncio.CancelledError

    monkeypatch.setenv("AMLPRO_HEALTH_INTERVAL_HOURS", "6")
    monkeypatch.setattr(health, "check_all", fake_check_all)
    monkeypatch.setattr(health, "_latest_check_age_hours", lambda: 1.0)
    monkeypatch.setattr(health, "_offline_due", lambda: ["bitcoin"])
    monkeypatch.setattr(health, "record_job_run", lambda **kwargs: None)
    monkeypatch.setattr(health.asyncio, "sleep", fake_sleep)
    try:
        asyncio.run(health.background_loop(first_delay=0))
    except asyncio.CancelledError:
        pass

    assert calls == [{"networks": ["bitcoin"], "retry_offline": False, "retry_delay": 30}]
