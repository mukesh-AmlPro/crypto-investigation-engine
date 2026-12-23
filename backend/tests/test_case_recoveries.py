"""S8.15.02 recovery ledger: stages, no double counting, evidence and case access."""
from app.auth import get_current_user
from app.main import app
from test_case_losses import MATE, OTHER, OWNER, TX1
from test_case_management import client  # noqa: F401  (fixture)


def _case(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: OWNER)
    cid = client.post("/api/v1/cases", json={"title": "Recovery case"}).json()["id"]
    client.post(f"/api/v1/cases/{cid}/losses", json={"occurred_on": "2026-11-01", "asset": "USDT", "basis": "confirmed", "amount": "1000",
                                                     "network": "ethereum", "tx_hash": TX1})
    client.post(f"/api/v1/cases/{cid}/losses", json={"occurred_on": "2026-11-01", "asset": "USDT", "basis": "estimated", "amount": "5000",
                                                     "network": "ethereum", "basis_note": "client estimate"})
    return cid, f"/api/v1/cases/{cid}/recoveries"


def _entry(**kw):
    return {"occurred_on": "2026-11-05", "stage": "frozen", "asset": "usdt", "network": "ethereum", "amount": "800", "evidence": "Exchange letter EX-3", **kw}


def _totals(client, url):
    [g] = client.get(url).json()["summary"]["by_asset"]
    return {k: g[k] for k in ("confirmed_loss", "frozen", "seized", "returned", "released", "recovered_percent")}


def test_funds_moving_between_stages_are_counted_once(client, monkeypatch):
    cid, url = _case(client, monkeypatch)
    frozen = client.post(url, json=_entry()).json()
    assert _totals(client, url) == {"confirmed_loss": "1000", "frozen": "800", "seized": "0", "returned": "0", "released": "0", "recovered_percent": "0.0"}
    back = client.post(url, json=_entry(stage="returned", amount="300", occurred_on="2026-11-20", follows=frozen["id"], asset="", network=""))
    assert back.status_code == 201 and back.json()["asset"] == "USDT" and back.json()["network"] == "ethereum"
    client.post(url, json=_entry(stage="released", amount="100", occurred_on="2026-11-21", follows=frozen["id"]))
    assert _totals(client, url) == {"confirmed_loss": "1000", "frozen": "400", "seized": "0", "returned": "300", "released": "100", "recovered_percent": "30.0"}
    too_much = client.post(url, json=_entry(stage="returned", amount="400.01", occurred_on="2026-11-22", follows=frozen["id"]))
    assert too_much.status_code == 422 and "Only 400 USDT" in too_much.json()["detail"]
    assert client.post(f"{url}/{frozen['id']}/retract", json={"reason": "typing mistake"}).status_code == 409
    assert client.post(f"{url}/{back.json()['id']}/retract", json={"reason": "typing mistake"}).status_code == 200
    assert _totals(client, url)["frozen"] == "700" and _totals(client, url)["returned"] == "0"
    events = [e["event_type"] for e in client.get(f"/api/v1/cases/{cid}/events").json()]
    assert events.count("recovery_entry_added") == 3 and events.count("recovery_entry_withdrawn") == 1


def test_impossible_steps_and_missing_evidence_are_refused(client, monkeypatch):
    _, url = _case(client, monkeypatch)
    first = client.post(url, json=_entry()).json()["id"]
    done = client.post(url, json=_entry(stage="returned", amount="800", occurred_on="2026-11-06", follows=first)).json()["id"]
    for bad in (_entry(evidence="   "), _entry(evidence="x"), _entry(occurred_on="2099-01-01"), _entry(occurred_on="2026-02-30"), _entry(amount="0"), _entry(asset=""),
                _entry(network="nowhere"), _entry(tx_hash="0x12"), _entry(stage="frozen", follows=done, amount="1"),
                _entry(stage="seized", follows=first, amount="1", occurred_on="2026-11-01"), _entry(stage="seized", follows=first, amount="1", asset="BTC")):
        assert client.post(url, json=bad).status_code == 422, bad
    assert client.post(url, json=_entry(stage="returned", follows="missing")).status_code == 404


def test_recovery_without_or_above_a_confirmed_loss_is_flagged_not_hidden(client, monkeypatch):
    _, url = _case(client, monkeypatch)
    client.post(url, json=_entry(stage="returned", amount="1200"))
    client.post(url, json=_entry(stage="frozen", asset="BTC", network="bitcoin", amount="1"))
    s = client.get(url).json()["summary"]
    assert {g["asset"]: g["recovered_percent"] for g in s["by_asset"]} == {"USDT": "120.0", "BTC": None}
    assert len(s["issues"]) == 2 and any("More USDT" in i for i in s["issues"]) and any("BTC on bitcoin" in i for i in s["issues"])


def test_only_people_on_the_case_can_read_or_write(client, monkeypatch):
    _, url = _case(client, monkeypatch)
    for person in (MATE, OTHER):
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda p=person: p)
        assert client.get(url).status_code in (403, 404) and client.post(url, json=_entry()).status_code in (403, 404)
