"""Risk decisions that can be checked and that end (final roadmap, stage 2: R01-03, R01-07, R01-10, R02-09, R02-10, R03-09, R05-02, R05-04, R05-06, O04-09, S04-09).
List files, labels and wallets are TEST FIXTURE data."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import auth, operator_notice
from app.auth import get_current_user
from app.chains.base import ChainError, now_iso
from app.db import connect
from app.intel import kyt_decisions, org_lists, risk, sanctions, sanctions_asof, screening
from app.intel.labels import add_label, labels_for
from app.main import app
from test_case_management import client  # noqa: F401

A, B = "0x" + "a1" * 20, "0x" + "b2" * 20
NOW = datetime(2027, 1, 2, tzinfo=timezone.utc)


def sdn(*entries, day="01/02/2027"):
    rows = "".join(f"""<sdnEntry><uid>{uid}</uid><lastName>{name}</lastName><sdnType>Entity</sdnType><programList><program>{program}</program></programList><idList><id><uid>1</uid>
        <idType>Digital Currency Address - ETH</idType><idNumber>{address}</idNumber></id></idList></sdnEntry>""" for uid, name, program, address in entries)
    return f"<sdnList><publshInformation><Publish_Date>{day}</Publish_Date></publshInformation>{rows or '<sdnEntry><uid>9</uid><lastName>NOBODY</lastName></sdnEntry>'}</sdnList>".encode()


def at(version: str, moment: str):
    with connect() as db:
        db.execute("UPDATE sanctions_versions SET retrieved_at=? WHERE id=?", (moment + "T12:00:00+00:00", version))


# ------------------------------------------------------------------ the score
def given(**change):
    base = {"sanctions": {"classification": "No match found", "confirmed": [], "potential": [], "historical": []}, "exposure": {"direct_sanctioned": [], "direct_high_risk": [{"address": B}]},
            "behaviour": {"sample_transfers": 12, "triggered": ["rapid_movement"]}, "labels": [], "counterparty_labels": {B: [{"id": "L2", "label": "TEST FIXTURE", "category": "mixer", "classification": "PUBLICLY REPORTED", "source": "S"}]},
            "coverage": {"transfers": 12, "complete_history": False}, "counterparties": [{"address": B}, {"address": A}], "last_seen": "2026-12-20T00:00:00+00:00", "as_of": NOW}
    return {**base, **change}


CASES = {"mixer counterparty": {}, "sanctioned": {"sanctions": {"classification": "Confirmed sanctions address match", "confirmed": [{"entity_name": "X", "entity_uid": "77", "source": "OFAC SDN List", "last_version": "v1"}], "potential": [], "historical": []}},
         "own label": {"labels": [{"id": "L1", "label": "TEST FIXTURE", "category": "ransomware", "classification": "INDEPENDENTLY VERIFIED", "source": "S", "last_reviewed": "2026-12-01"}]},
         "nothing read": {"coverage": {"transfers": 0, "complete_history": None}, "counterparties": [], "counterparty_labels": {}, "exposure": {"direct_sanctioned": [], "direct_high_risk": []}, "behaviour": None, "last_seen": None}}


@pytest.mark.parametrize("name", CASES)
def test_the_shown_parts_add_up_to_the_shown_score(name):
    r = risk.assess(**given(**CASES[name]))
    parts = [f for f in r["factors"] if f["available"]]
    total = sum(f["contribution"] for f in parts) * 100 / sum(f["weight"] for f in parts) if parts else None
    floors = [float(o.split("minimum score of ")[1].split(" ")[0].rstrip(".")) for o in r["overrides"]]
    if r["band"] == "Insufficient data":
        assert r["score"] is None
    else:
        assert r["score"] == pytest.approx(max([total, *floors]), abs=0.06) and r["band"] == risk.band(r["score"])


def test_the_evidence_names_the_records_that_counted():
    own = risk.assess(**given(**CASES["own label"]))
    by = {f["factor"]: f.get("records") for f in own["factors"]}
    assert by["attribution"] == [{"kind": "label", "id": "L1", "updated_at": "2026-12-01"}] and by["relationships"] == [{"kind": "label", "id": "L2", "updated_at": None, "address": B}]
    listed = risk.assess(**given(**CASES["sanctioned"]))
    assert listed["factors"][0]["records"] == [{"kind": "sanctions", "id": "77", "list": "OFAC SDN List", "version": "v1"}]


@pytest.mark.parametrize("name", CASES)
def test_a_saved_score_is_worked_out_again_from_its_inputs(name):
    saved = json.loads(json.dumps(risk.assess(**given(**CASES[name]))))
    assert risk.same_score_again(saved)["same"] is True and len(saved["inputs_sha256"]) == 64
    changed = {**saved, "score": 1.0, "band": "Low"}
    assert risk.same_score_again(changed)["same"] is False
    assert risk.same_score_again({**saved, "inputs": {**saved["inputs"], "methodology_version": "risk-0.1"}})["same"] is None and risk.same_score_again({})["same"] is None


def test_a_real_label_row_carries_its_id_into_the_score(client):
    with connect() as db:
        add_label(db, network="ethereum", address=A, label="TEST FIXTURE", category="scam", classification="PUBLICLY REPORTED", source="TEST FIXTURE", evidence_reference="x")
        rows = labels_for(db, "ethereum", [A])[A]
    got = risk.assess(**given(labels=rows))
    assert next(f for f in got["factors"] if f["factor"] == "attribution")["records"][0]["id"] == rows[0]["id"] and risk.same_score_again(got)["same"]


# ------------------------------------------------------------------ an exception ends
def test_an_accepted_risk_ends_on_its_last_day():
    row = {"valid_until": "2027-01-10", "approver_user_id": None}
    yes, no = {"outcome": "approved"}, {"outcome": "declined"}
    assert [kyt_decisions.state(row, a, today) for a, today in ((None, "2027-01-10"), (None, "2027-01-11"), (yes, "2027-01-11"), (no, "2027-01-11"))] == ["recorded", "expired", "expired", "approval_declined"]
    assert kyt_decisions.state({"valid_until": None, "approver_user_id": "x"}, None) == "awaiting_approval"
    for bad in (None, date.today() - timedelta(days=2), date.today() + timedelta(days=400)):
        with pytest.raises(Exception, match="last day"):
            kyt_decisions._last_day(kyt_decisions.DecisionIn(kind="address", screening_id="0" * 36, decision="accept_risk", rationale="r", valid_until=bad))
    with pytest.raises(Exception, match="Only an accepted risk"):
        kyt_decisions._last_day(kyt_decisions.DecisionIn(kind="address", screening_id="0" * 36, decision="hold", rationale="r", valid_until=date.today()))


def test_a_whitelist_entry_ends_and_waits_for_a_review(client, monkeypatch):
    made = client.post("/api/v1/org-lists", json={"list": "whitelist", "network": "ethereum", "address": A, "reason": "own treasury"}).json()
    assert made["valid_until"] == (org_lists.today() + timedelta(days=365)).isoformat() and made["expired"] is False
    assert client.post("/api/v1/org-lists", json={"list": "whitelist", "network": "ethereum", "address": A, "valid_until": "2040-01-01"}).status_code == 422
    assert client.post("/api/v1/org-lists", json={"list": "blacklist", "network": "ethereum", "address": B, "valid_until": made["valid_until"]}).status_code == 422
    client.post("/api/v1/org-lists", json={"list": "blacklist", "network": "ethereum", "address": B})
    later = org_lists.today() + timedelta(days=366)
    with connect() as db:
        assert set(org_lists.lookup(db, "default", "ethereum", [A, B])) == {A, B}
        monkeypatch.setattr(org_lists, "today", lambda: later)
        assert set(org_lists.lookup(db, "default", "ethereum", [A, B])) == {B}            # the blacklist has no end
    listed = client.get("/api/v1/org-lists").json()
    assert [(x["address"], x["expired"]) for x in listed["to_review"]] == [(A, True)]


# ------------------------------------------------------------------ the list of another day
def test_the_time_off_the_list_reads_as_off(client):
    v1 = sanctions.ingest(sdn(("1", "OLD NAME", "CYBER2", A)))["version_id"]
    v2 = sanctions.ingest(sdn(day="03/01/2026"))["version_id"]
    v3 = sanctions.ingest(sdn(("1", "NEW NAME", "DPRK3", A), day="06/01/2026"))["version_id"]
    v4 = sanctions.ingest(sdn(("1", "LAST NAME", "DPRK3", A), day="09/01/2026"))["version_id"]
    for version, moment in ((v1, "2026-01-01"), (v2, "2026-03-01"), (v3, "2026-06-01"), (v4, "2026-09-01")):
        at(version, moment)
    got = {day: client.get("/api/v1/intel/sanctions/as-of", params={"address": A, "date": day}).json() for day in ("2025-12-01", "2026-02-01", "2026-04-01", "2026-07-01", "2026-10-01")}
    assert [x["status"] for x in got.values()] == ["unknown", "listed", "not listed in ingested lists", "listed", "listed"]
    assert [got[d]["matches"][0]["entity_name"] for d in ("2026-02-01", "2026-07-01", "2026-10-01")] == ["OLD NAME", "NEW NAME", "LAST NAME"]
    assert got["2026-02-01"]["matches"][0]["programs"] == ["CYBER2"] and got["2026-04-01"]["matches"][0]["removed_seen_at"].startswith("2026-03-01")
    assert len(got["2026-10-01"]["matches"][0]["times_on_the_list"]) == 2


def test_a_screening_is_checked_again_with_its_own_list_version(client):
    first = sanctions.ingest(sdn(("1", "X", "CYBER2", A)))["version_id"]
    same = sanctions.ingest(sdn(("1", "X", "CYBER2", A), day="01/03/2027"))["version_id"]
    second = sanctions.ingest(sdn(("2", "Y", "CYBER2", B), day="01/04/2027"))["version_id"]
    ask = lambda version, network="ethereum", address=A: client.get("/api/v1/intel/sanctions/check-version", params={"network": network, "address": address, "version_id": version}).json()  # noqa: E731
    assert [ask(v)["classification"] for v in (first, same, second)] == ["Confirmed sanctions address match", "Confirmed sanctions address match", "No match found"]
    assert ask(first)["entries_sha256"] == ask(same)["entries_sha256"] and ask(first, "polygon")["classification"] == "Potential match" and ask(first)["matches"][0]["entity_name"] == "X"
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM sanctions_entry_sets").fetchone()[0] == 2          # an unchanged list is kept once
        db.execute("DELETE FROM sanctions_version_entries WHERE version_id=?", (same,))
    assert ask(same)["classification"] is None and client.get("/api/v1/intel/sanctions/check-version", params={"network": "ethereum", "address": A, "version_id": "unknown-version"}).status_code == 404
    with connect() as db:
        db.execute("UPDATE sanctions_entry_sets SET entries=(SELECT entries FROM sanctions_entry_sets ORDER BY sha256 LIMIT 1)")
        broken = [v for v in (first, second) if _broken(db, v)]
    assert len(broken) == 1


def _broken(db, version):
    try:
        sanctions_asof.entries_of(db, version)
    except Exception as exc:
        return "SHA-256" in str(exc.detail)
    return False


def test_the_delay_of_the_list_and_two_failures_in_a_row(client, monkeypatch):
    for day, moment in (("01/01/2026", "2026-06-01"), ("06/02/2026", "2026-06-02"), ("06/05/2026", "2026-06-07")):
        at(sanctions.ingest(sdn(("1", "X", "CYBER2", A), day=day))["version_id"], moment)
    with connect() as db:
        d = sanctions.delays(db)
    assert (d["versions"], d["median_hours"], d["longest_hours"]) == (2, 36.0, 60.0)               # the first version was published before AMLPro read any
    sent = []
    monkeypatch.setenv("AMLPRO_SMTP_FROM", "sender@example.test")
    monkeypatch.setenv("AMLPRO_BREVO_API_KEY", "test-not-real")
    monkeypatch.setattr(auth, "_send_email", lambda to, subject, body: sent.append((to, subject)))
    steps = []
    for _ in range(3):
        sanctions._record_failure(str(len(steps)), "test://", "down")
        steps.append(operator_notice.sanctions_list())
    assert steps == [None, "began", None] and [s[1] for s in sent] == ["AMLPro: the OFAC list could not be refreshed"]
    with connect() as db:
        assert [n["key"] for n in operator_notice.open_notices(db)] == ["sanctions-list"]
    sanctions.ingest(sdn(("1", "X", "CYBER2", A), day="06/09/2026"))
    assert operator_notice.sanctions_list() == "ended" and operator_notice.sanctions_list() is None and sent[-1][1].startswith("AMLPro: over:")


def test_little_room_and_unreadable_networks_are_told_once(client, monkeypatch):
    import shutil
    from app.chains.health import ensure_health_schema
    monkeypatch.setattr(operator_notice.shutil, "disk_usage", lambda _p: shutil._ntuple_diskusage(100, 95, 5))
    assert [operator_notice.disk(), operator_notice.disk()] == ["began", None]
    monkeypatch.setattr(operator_notice.shutil, "disk_usage", lambda _p: shutil._ntuple_diskusage(100, 50, 50))
    assert operator_notice.disk() == "ended" and operator_notice.networks() is None
    with connect() as db:
        ensure_health_schema(db)
        for i in range(6):
            db.execute("INSERT INTO network_health (network,status,checked_at) VALUES (?,?,?)", (f"n{i}", "OFFLINE" if i < 3 else "LIVE", now_iso()))
    assert operator_notice.networks() == "began"
    with connect() as db:
        db.execute("UPDATE network_health SET status='LIVE' WHERE network='n0'")
    assert operator_notice.networks() == "ended"


# ------------------------------------------------------------------ screening
class Chain:
    id, name, symbol, family, sources, history_note = "ethereum", "Ethereum", "ETH", "EVM", [], ""

    def validate(self, a):
        if not a.startswith("0x"):
            raise ValueError("no address")
        return a.lower()

    async def transaction(self, _hash):
        return {"tx_hash": "0x" + "1" * 64, "from": A, "to": B, "status": "failed", "transfers": [{"from_address": A, "to_address": "0x" + "c3" * 20, "contract": B}],
                "logs": [{"address": B, "owner": A, "spender": "0x" + "d4" * 20}]}

    async def history(self, address, limit, cursor=None):
        return {"items": [], "complete_history": True, "next_cursor": None}

    async def balance(self, address):
        raise ChainError("TEST FIXTURE")


def test_every_party_has_its_role_and_a_failed_transaction_says_so(client, monkeypatch):
    sanctions.ingest(sdn(("1", "X", "CYBER2", A)))
    monkeypatch.setattr(screening, "get_adapter", lambda _n: Chain())
    d = client.post("/api/v1/intel/screen/transaction", json={"network": "ethereum", "tx_hash": "0x" + "1" * 64}).json()
    roles = {r["address"]: r["roles"] for r in d["results"]}
    assert roles == {A: ["sender", "owner"], B: ["receiver", "token or contract", "named in a log"], "0x" + "c3" * 20: ["receiver"], "0x" + "d4" * 20: ["spender"]}
    assert d["executed"] is False and all("nothing moved" in " ".join(r["reasons"]) for r in d["results"])


def test_two_equal_screenings_have_one_fingerprint(client, monkeypatch):
    sanctions.ingest(sdn(("1", "X", "CYBER2", A)))
    monkeypatch.setattr(screening, "get_adapter", lambda _n: Chain())
    run = lambda address=B, **more: client.post("/api/v1/intel/screen", json={"network": "ethereum", "addresses": [address], **more}).json()["results"][0]["decided_on"]  # noqa: E731
    first = run()
    assert run()["sha256"] == first["sha256"] and first["method"] == screening.METHODOLOGY and first["sanctions_list"]
    assert len({first["sha256"], run(A)["sha256"], run(check_exposure=False)["sha256"]}) == 3
    with connect() as db:
        add_label(db, network="ethereum", address=B, label="TEST FIXTURE", category="scam", classification="PUBLICLY REPORTED", source="TEST FIXTURE", evidence_reference="x")
    labelled = run()["sha256"]
    sanctions.ingest(sdn(("1", "X", "CYBER2", A), day="01/05/2027"))
    assert len({first["sha256"], labelled, run()["sha256"]}) == 3
