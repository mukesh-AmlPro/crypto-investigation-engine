"""S7.23 AWRM/ATRM model cards and reproducible replay (TEST FIXTURE inputs)."""
from test_case_management import client  # noqa: F401

INPUTS = {"sanctions": {"classification": "No match"}, "exposure": {"direct_sanctioned": [], "direct_high_risk": [], "historical_sanctioned": []},
          "behaviour": None, "labels": [{"category": "scam", "classification": "PUBLICLY REPORTED", "label": "TEST FIXTURE", "source": "test"}],
          "counterparty_labels": {}, "coverage": {"transfers": 40, "complete_history": True}, "counterparties": [],
          "last_seen": "2026-12-01T00:00:00+00:00"}


def test_cards_and_replay_is_reproducible(client):
    m = client.get("/api/v1/risk-models").json()
    assert {c["model"] for c in m["models"]} == {"AWRM", "ATRM"} and m["models"][0]["weights"]["sanctions"] == 25
    body = {"inputs": INPUTS, "as_of": "2026-12-19T00:00:00Z"}
    a, b = client.post("/api/v1/risk-models/awrm/replay", json=body).json(), client.post("/api/v1/risk-models/awrm/replay", json=body).json()
    assert a["score"] == b["score"] and a["inputs_sha256"] == b["inputs_sha256"] and a["band"]
    later = client.post("/api/v1/risk-models/awrm/replay", json={**body, "as_of": "2028-01-01T00:00:00Z"}).json()
    assert later["inputs_sha256"] != a["inputs_sha256"]
    assert client.post("/api/v1/risk-models/awrm/replay", json={"inputs": {"nope": 1}, "as_of": "2026-12-19"}).status_code == 422


def test_card_says_what_the_code_does(client):
    """Weights, bands and minimum scores are asked from the scoring code, so the card cannot drift away from it."""
    from app.intel import risk
    wallet, tx = client.get("/api/v1/risk-models").json()["models"]
    assert sum(f["weight"] for f in wallet["factors"]) == 100 and {f["factor"]: f["weight"] for f in wallet["factors"]} == risk.WEIGHTS and all(f["name"] and f["how"] for f in wallet["factors"])
    rules = " ".join(wallet["minimum_rules"])
    assert len(wallet["minimum_rules"]) == 5 and all(x in rules for x in ("90 (Critical)", "60 (High)", "40 (Medium)", "30 (Medium)")) and "ehaviour" not in rules, "behaviour sets no minimum since risk-0.5"
    scam = next(x for x in wallet["label_minimums"] if x["category"] == "scam")["minimums"]
    assert scam == {"OFFICIALLY CONFIRMED": 75, "INDEPENDENTLY VERIFIED": 75, "PUBLICLY REPORTED": 60, "COMMUNITY LABEL": 30, "HEURISTIC": 30}
    assert next(x for x in wallet["label_minimums"] if x["category"] == "gambling")["minimums"] == {}
    assert [f["score"] for f in tx["findings"]] == [95, 70, 70, 75, 60, 30] and tx["not_checked"]
    assert wallet["history"][-1]["version"] in wallet["version"] and tx["history"][-1]["version"] in tx["version"], "a new version needs a line in HISTORY"


def test_measurements_are_the_stored_ones():
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("risk_model_evidence", root / "backend" / "scripts" / "risk_model_evidence.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert script.TARGET.read_text(encoding="utf-8") == script.text(), "run: cd backend && PYTHONPATH=. python scripts/risk_model_evidence.py"
    data = script.collect()
    from app.intel import risk
    assert (data["wallet_version"], data["transaction_version"]) == (risk.METHODOLOGY_VERSION, risk.TX_METHODOLOGY_VERSION)


def test_known_errors_stand_in_the_documents_they_name():
    """No new claims: every figure in the list is written in the named document."""
    import re
    from pathlib import Path

    from app.intel.risk_models import KNOWN_ERRORS
    root = Path(__file__).resolve().parents[2]
    for items in KNOWN_ERRORS.values():
        for text, source in items:
            document = " ".join((root / source).read_text(encoding="utf-8").split())
            for number in re.findall(r"\b\d+ of (?:the )?\d+\b", text):
                assert re.search(number.replace(" of ", " of (the )?"), document), (number, source)
    method = " ".join((root / "docs/RISK_METHODOLOGY.md").read_text(encoding="utf-8").split())
    assert "a wallet with a layering pattern and no other finding is now Low" in method and "They do not validate it against real outcomes" in method


def test_decision_belongs_to_the_running_version_and_hides_the_person_from_others(client):
    from app.auth import get_current_user, require_recent_authentication
    from app.main import app
    admin = {"id": "rm-admin", "email": "rm-owner@example.test", "role": "super_admin", "tenant_id": "default", "is_active": 1}
    url = "/api/v1/risk-models"
    app.dependency_overrides[get_current_user] = lambda: admin
    app.dependency_overrides[require_recent_authentication] = lambda: True
    try:
        version = client.get(url).json()["running_version"]["AWRM"]
        assert client.post(url + "/decisions", json={"model": "AWRM", "version": "risk-9.9-other", "status": "approved", "note": "TEST FIXTURE"}).status_code == 201
        wallet = client.get(url).json()["models"][0]
        assert wallet["decision"] is None or wallet["decision"]["version"] == version, "an approval of another version is not one of this version"
        client.post(url + "/decisions", json={"model": "AWRM", "version": version, "status": "rejected", "note": "TEST FIXTURE reason"})
        assert client.get(url).json()["models"][0]["decision"]["decided_by"] == admin["email"]
        app.dependency_overrides[get_current_user] = lambda: {**admin, "id": "x", "role": "investigator"}
        seen = client.get(url)
        assert seen.json()["models"][0]["decision"]["decided_by"] == "Super Admin" and admin["email"] not in seen.text
        assert client.post(url + "/decisions", json={"model": "AWRM", "version": version, "status": "approved", "note": "TEST FIXTURE"}).status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(require_recent_authentication, None)


TX = {"transfers": [{"from_address": "TEST-A", "to_address": "TEST-B", "amount": "1"}],
      "screening": {"TEST-A": {"classification": "No match found"}, "TEST-B": {"classification": "Potential match"}}}


def test_transaction_replay_is_reproducible_and_says_the_version(client):
    """ATRM replay: same frozen inputs give the same score and hash; a saved older version is named, never hidden."""
    from app.intel import risk
    a = client.post("/api/v1/risk-models/atrm/replay", json={"inputs": TX}).json()
    b = client.post("/api/v1/risk-models/atrm/replay", json={"inputs": TX, "version": risk.TX_METHODOLOGY_VERSION}).json()
    assert (a["model"], a["version"], a["score"], a["band"]) == ("ATRM", risk.TX_METHODOLOGY_VERSION, 70, risk.band(70))
    assert a["inputs_sha256"] == b["inputs_sha256"] and a["version_matches"] is None and b["version_matches"] is True
    assert a["result"]["methodology_version"] == risk.TX_METHODOLOGY_VERSION
    old = client.post("/api/v1/risk-models/atrm/replay", json={"inputs": TX, "version": "tx-risk-0.5"}).json()
    assert old["version_matches"] is False and "tx-risk-0.5" in old["version_note"] and old["score"] == a["score"]
    clean = {**TX, "screening": {"TEST-A": {"classification": "No match found"}, "TEST-B": {"classification": "No match found"}}}
    assert client.post("/api/v1/risk-models/atrm/replay", json={"inputs": clean}).json()["band"] == "Low"
    other = client.post("/api/v1/risk-models/atrm/replay", json={"inputs": clean}).json()
    assert other["inputs_sha256"] != a["inputs_sha256"]


def test_transaction_replay_never_turns_missing_evidence_into_low(client):
    unscreened = {**TX, "screening": {}}
    r = client.post("/api/v1/risk-models/atrm/replay", json={"inputs": unscreened}).json()
    assert r["band"] == "Insufficient data" and r["score"] is None
    empty = client.post("/api/v1/risk-models/atrm/replay", json={"inputs": {}}).json()
    assert empty["band"] == "Insufficient data"


def test_transaction_replay_rejects_bad_inputs(client):
    post = lambda body: client.post("/api/v1/risk-models/atrm/replay", json=body).status_code  # noqa: E731
    assert post({"inputs": {"nope": 1}}) == 422
    assert post({"inputs": {**TX, "documented": {"source": "x"}}}) == 422
    assert post({"inputs": {**TX, "labels": {"TEST-B": [{"classification": "PUBLICLY REPORTED"}]}}}) == 200, "a label without a category is no finding"
    assert post({"inputs": TX, "as_of": "2026-12-19"}) == 422
    assert post({"inputs": {"transfers": "x"}}) == 422


def test_wallet_replay_names_the_saved_version(client):
    from app.intel import risk
    body = {"inputs": INPUTS, "as_of": "2026-12-19T00:00:00Z"}
    same = client.post("/api/v1/risk-models/awrm/replay", json={**body, "version": risk.METHODOLOGY_VERSION}).json()
    older = client.post("/api/v1/risk-models/awrm/replay", json={**body, "version": "risk-0.1"}).json()
    assert same["version_matches"] is True and older["version_matches"] is False and "risk-0.1" in older["version_note"]
    assert same["inputs_sha256"] == older["inputs_sha256"], "the version check does not change what was scored"


def test_replay_needs_sign_in(monkeypatch):
    from fastapi.testclient import TestClient

    from app.auth import get_current_user
    from app.main import app
    monkeypatch.delitem(app.dependency_overrides, get_current_user, raising=False)
    anon = TestClient(app)
    assert anon.post("/api/v1/risk-models/atrm/replay", json={"inputs": TX}).status_code in (401, 403)


def test_weight_sensitivity_applies_each_weight_and_puts_the_running_ones_back():
    """S7.23 (R14): one weight changes at a time, a moved band is named, and the running weights are the same object afterwards."""
    import importlib.util
    from pathlib import Path

    from app.intel import risk
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("risk_model_evidence", root / "backend" / "scripts" / "risk_model_evidence.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    running, seen = risk.WEIGHTS, []

    def run(case):  # a stand-in scorer that reads the weights the way the real one does
        seen.append(dict(risk.WEIGHTS))
        score = 24 + risk.WEIGHTS["recency"] - 5 if case["id"] == "near" else 10
        return {"band": risk.band(score), "score": score, "overrides": ["rule"] if case["id"] == "fixed" else []}

    cases = [{"id": "near", "expect": ["Low"]}, {"id": "fixed", "expect": ["Low"]}]
    out = script.weight_sensitivity(cases, run)
    assert risk.WEIGHTS is running and out["set_by_minimum_rule"] == ["fixed"] and out["cases"] == 2
    recency = {v["change_percent"]: v for v in next(f for f in out["factors"] if f["factor"] == "recency")["variants"]}
    assert recency[20]["band_changed"] == ["near"] and recency[20]["outside_expected"] == ["near"] and recency[20]["weight"] == 6
    assert recency[-20]["band_changed"] == [] and recency[50]["largest_score_change"] == 2.5
    assert all(sum(w[k] != running[k] for k in running) <= 1 for w in seen), "only one weight may change at a time"
    assert [f["factor"] for f in out["factors"]] == list(running)

    stored = script.collect()["weight_sensitivity"]
    assert stored["changes_percent"] == [-50, -20, 20, 50] and "not real outcomes" in stored["note"]
    assert any(v["largest_score_change"] > 0 for f in stored["factors"] for v in f["variants"]), "a changed weight must change some weighted score"
