"""Expired counts are served at once and refreshed once in the background."""
import threading
import time

import pytest

from app import count_cache as r, db_intelligence


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(r, "memory", {})
    monkeypatch.setattr(r, "refreshing", set())


def _until(check):
    end = time.time() + 5
    while not check() and time.time() < end:
        time.sleep(0.01)
    assert check()


def test_an_expired_value_is_returned_without_waiting_and_counted_once():
    gate, calls = threading.Event(), []

    def slow():
        calls.append(1)
        gate.wait(5)
        return "new"
    r.memory["k"] = (time.time() - 100, "old")
    assert [r.cached("k", 60, slow) for _ in range(5)] == ["old"] * 5
    gate.set()
    _until(lambda: r.cached("k", 60, slow) == "new")
    assert len(calls) == 1


def test_a_failed_refresh_keeps_the_old_value_and_can_run_again():
    r.memory["k"] = (time.time() - 100, "old")
    assert r.cached("k", 60, lambda: 1 / 0) == "old"
    _until(lambda: "k" not in r.refreshing)
    assert r.cached("k", 60, lambda: "new") == "old"
    _until(lambda: r.memory["k"][1] == "new")


def test_fresh_first_and_very_old_values():
    r.memory["k"] = (time.time(), "fresh")
    assert r.cached("k", 60, lambda: "x") == "fresh"
    assert r.cached("first", 60, lambda: "counted") == "counted"
    r.memory["k"] = (time.time() - r.MAX_STALE - 1, "ancient")
    assert r.cached("k", 60, lambda: "counted") == "counted"


def test_the_last_result_survives_a_restart_and_a_version_change_drops_it(monkeypatch):
    assert r.cached("k", 60, lambda: {"n": 1}) == {"n": 1}
    r.memory.clear()                                                       # as after a restart
    assert r.cached("k", 60, lambda: 1 / 0) == {"n": 1}
    r.memory.clear()
    monkeypatch.setattr(r, "VERSION", r.VERSION + 1)
    assert r.cached("k", 60, lambda: {"n": 2}) == {"n": 2}


def test_the_database_page_never_waits_for_the_count(monkeypatch):
    gate, calls = threading.Event(), []

    def slow():
        calls.append(1)
        gate.wait(5)
        return {"storage": {}, "n": len(calls)}
    monkeypatch.setattr(db_intelligence, "compute", slow)
    page = lambda refresh=False: db_intelligence.database_intelligence(refresh=refresh, user={})  # noqa: E731
    first = [page(), page(True), page()]
    assert all(d["counting"] and "storage" not in d for d in first) and len(calls) == 1
    gate.set()
    _until(lambda: not page()["counting"])
    assert page()["n"] == 1
    gate.clear()
    assert page(True) == {"storage": {}, "n": 1, "cached": True, "counting": True}          # old figures while the new count runs
    gate.set()
    _until(lambda: page()["n"] == 2 and not page()["counting"])


def test_a_failed_first_count_is_tried_again(monkeypatch):
    monkeypatch.setattr(db_intelligence, "compute", lambda: 1 / 0)
    assert db_intelligence.database_intelligence(refresh=False, user={})["counting"] in (True, False)
    _until(lambda: "database" not in r.refreshing)
    monkeypatch.setattr(db_intelligence, "compute", lambda: {"storage": {}})
    db_intelligence.database_intelligence(refresh=False, user={})
    _until(lambda: "storage" in db_intelligence.database_intelligence(refresh=False, user={}))
