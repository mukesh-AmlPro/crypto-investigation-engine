"""S1.16 zero-spend gates: every external host has a cost decision, and paid AI fails closed before any request."""
import re
from pathlib import Path

import httpx
import pytest

from app import zero_spend
from app.intel import llm

APP = Path(__file__).resolve().parents[1] / "app"
HOST = re.compile(r"https://([a-z0-9][a-z0-9.-]*\.[a-z]{2,})", re.I)


def _hosts_in_code() -> dict[str, str]:
    found = {}
    for path in APP.rglob("*.py"):
        for match in HOST.finditer(path.read_text(encoding="utf-8")):
            found.setdefault(match.group(1).lower().rstrip("."), str(path.relative_to(APP)))
    return found


def test_every_external_host_in_backend_code_has_a_zero_spend_class():
    missing = {h: f for h, f in _hosts_in_code().items() if zero_spend.cost_class(h) is None}
    assert not missing, ("Add these hosts to app/zero_spend.py with a free cost class (or remove them): "
                         + ", ".join(f"{h} ({f})" for h, f in sorted(missing.items())))


def test_register_has_only_free_classes_and_no_stale_entries():
    assert set(zero_spend.HOST_COSTS.values()) <= set(zero_spend.CLASSES)
    assert zero_spend.summary()["paid_hosts"] == 0
    stale = set(zero_spend.HOST_COSTS) - set(_hosts_in_code())
    assert not stale, f"Remove hosts no longer named in backend code: {sorted(stale)}"


def test_free_tier_ai_hosts_are_registered_as_owner_free_tier():
    for host in zero_spend.FREE_TIER_LLM_HOSTS:
        assert zero_spend.cost_class(host) == zero_spend.OWNER_FREE_TIER


@pytest.mark.parametrize("url", ["https://api.openai.com/v1", "https://api.anthropic.com/v1",
                                 "https://llm.example.com/v1", "https://api.groq.com.evil.example/v1"])
def test_unlisted_hosted_ai_is_refused(url):
    with pytest.raises(zero_spend.ZeroSpendRefused):
        llm.check_url(url)


@pytest.mark.parametrize("url", ["https://api.groq.com/openai/v1", "https://generativelanguage.googleapis.com/v1beta/openai"])
def test_free_tier_ai_hosts_are_accepted(url):
    llm.check_url(url)


def test_local_model_is_not_a_spend_risk(monkeypatch):
    monkeypatch.setenv("AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS", "1")
    llm.check_url("http://127.0.0.1:11434")


def test_paid_ai_fails_closed_before_any_request(monkeypatch):
    monkeypatch.setenv("AMLPRO_LLM_PROVIDER", "openai-compatible")
    monkeypatch.setenv("AMLPRO_LLM_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("AMLPRO_LLM_MODEL", "any-model")
    monkeypatch.setenv("AMLPRO_LLM_API_KEY", "test-key-not-real")
    calls = []
    client = httpx.Client(transport=httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(200, json={})))
    with pytest.raises(zero_spend.ZeroSpendRefused):
        llm.complete([{"id": "E1", "text": "synthetic evidence"}], client=client)
    assert calls == []
