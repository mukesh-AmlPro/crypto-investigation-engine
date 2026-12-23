"""Expired counts are served at once and refreshed once in the background."""
import threading
import time

import pytest

from app import central_intel_routes as r


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(r, "_cache", {})
    monkeypatch.setattr(r, "_refreshing", set())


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
    r._cache["k"] = (time.time() - 100, "old")
    assert [r._cached("k", 60, slow) for _ in range(5)] == ["old"] * 5
    gate.set()
    _until(lambda: r._cached("k", 60, slow) == "new")
    assert len(calls) == 1


def test_a_failed_refresh_keeps_the_old_value_and_can_run_again():
    r._cache["k"] = (time.time() - 100, "old")
    assert r._cached("k", 60, lambda: 1 / 0) == "old"
    _until(lambda: "k" not in r._refreshing)
    assert r._cached("k", 60, lambda: "new") == "old"
    _until(lambda: r._cache["k"][1] == "new")


def test_fresh_first_and_very_old_values():
    r._cache["k"] = (time.time(), "fresh")
    assert r._cached("k", 60, lambda: "x") == "fresh"
    assert r._cached("first", 60, lambda: "counted") == "counted"
    r._cache["k"] = (time.time() - r.MAX_STALE - 1, "ancient")
    assert r._cached("k", 60, lambda: "counted") == "counted"
