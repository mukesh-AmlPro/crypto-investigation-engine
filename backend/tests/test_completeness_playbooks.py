"""Incomplete investigation detection (section 22) and playbooks (section 24). Trace dicts are TEST FIXTURE data."""
from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.intel import completeness, playbooks
from app.main import app
from tests.test_intel import fake_chain  # noqa: F401  (pytest fixture)


def node(address, hop, expanded=True, labels=None, flagged=False, complete=True, error=None, sanctions="No match"):
    n = {"address": address, "hop": hop, "expanded": expanded, "labels": labels or [], "flagged": flagged,
         "history_complete": complete, "sanctions": sanctions}
    if error:
        n["error"] = error
    return n


def trace(**kw):
    base = {"seed": "S", "direction": "both", "max_hops": 2, "nodes": [node("S", 0)], "edges": [], "exposures": [],
            "errors": [], "summary": {"sanctions_dataset": True}}
    base.update(kw)
    return base


def gap_ids(result):
    return {g["id"] for g in result["gaps"]}


def test_clean_trace_reports_checks_but_no_percentage():
    r = completeness.check(trace())
    assert r["gaps"] == [] and "percentage" in r["notice"]
    assert not any(isinstance(v, float) for v in r.values())


def test_one_direction_traces_flag_missing_source_or_destination():
    assert "missing_source" in gap_ids(completeness.check(trace(direction="forward")))
    assert "missing_destination" in gap_ids(completeness.check(trace(direction="backward")))


def test_unexpanded_errored_and_unlabelled_endpoints():
    t = trace(nodes=[node("S", 0), node("A", 1, expanded=False), node("B", 1, error="rate limited"), node("C", 2)],
              errors=[{"address": "B", "error": "rate limited"}])
    r = completeness.check(t)
    assert {"unresolved_intermediate", "insufficient_trace_depth", "indexing_gaps"} <= gap_ids(r)
    inter = next(g for g in r["gaps"] if g["id"] == "unresolved_intermediate")
    assert inter["addresses"] == ["A", "B"] and inter["suggested_next_step"]


def test_bridge_weak_attribution_and_partial_history():
    t = trace(nodes=[node("S", 0, complete=None),
                     node("BR", 1, labels=[{"category": "bridge", "classification": "OFFICIALLY CONFIRMED"}]),
                     node("X", 1, flagged=True, labels=[{"category": "scam", "classification": "UNVERIFIED"}])])
    ids = gap_ids(completeness.check(t))
    assert {"unresolved_bridge", "incomplete_attribution", "provider_history_limitations"} <= ids


def test_evm_token_flows_suggest_approval_review_only_on_evm():
    t = trace(edges=[{"from": "S", "to": "A", "contract": "0xtoken", "tx_hash": "h"}])
    assert "missing_approval_investigation" in gap_ids(completeness.check(t, "EVM"))
    assert "missing_approval_investigation" not in gap_ids(completeness.check(t, "UTXO"))


def test_exposures_and_missing_sanctions_dataset():
    t = trace(exposures=[{"address": "BAD"}], summary={"sanctions_dataset": False})
    assert {"missing_transaction_evidence", "sanctions_dataset"} <= gap_ids(completeness.check(t))


def test_missing_target_path_is_a_bounded_investigation_gap_not_a_negative_finding():
    target = "TARGET-TEST-FIXTURE"
    result = completeness.check(trace(target=target, target_found=False, max_hops=2,
                                      summary={"sanctions_dataset": True, "truncated": True}))
    gap = next(item for item in result["gaps"] if item["id"] == "target_path_not_found")
    assert gap["addresses"] == [target]
    assert "within the current trace bounds" in gap["detail"]
    assert "not proof" in gap["detail"]
    assert "Review per-address provider coverage" in gap["suggested_next_step"]
    assert "target_path_not_found" not in gap_ids(completeness.check(trace(target=target, target_found=True)))
    assert "target_path_not_found" not in gap_ids(completeness.check(trace(target=None, target_found=False)))


def test_trace_api_includes_completeness(fake_chain):
    from tests.test_intel import BAD, SEED
    r = TestClient(app).post("/api/v1/intel/trace", json={"network": "bitcoin", "seed": SEED, "direction": "forward", "max_hops": 2})
    assert r.status_code == 200, r.text
    assert "missing_source" in {g["id"] for g in r.json()["completeness"]["gaps"]}
    targeted = TestClient(app).post("/api/v1/intel/trace", json={"network": "bitcoin", "seed": SEED,
                                                                   "direction": "forward", "max_hops": 2, "target": BAD})
    assert targeted.status_code == 200, targeted.text
    explanation = targeted.json()["path_explanation"]
    assert explanation["status"] == "ok"
    assert explanation["findings"] and explanation["evidence"]
    assert all(f["evidence_ids"] for f in explanation["findings"])


def test_trace_api_explains_target_not_found_within_bounds(fake_chain):
    from tests.test_intel import HOP2, SEED
    response = TestClient(app).post("/api/v1/intel/trace", json={
        "network": "bitcoin", "seed": SEED, "direction": "forward", "max_hops": 2, "target": HOP2,
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["target_found"] is False and result["path_to_target"] is None
    gap = next(item for item in result["completeness"]["gaps"] if item["id"] == "target_path_not_found")
    assert gap["addresses"] == [HOP2]
    assert "not proof" in gap["detail"]


def test_all_required_playbooks_have_every_section():
    required = {"approval-phishing", "rug-pull", "exchange-hack", "bridge-laundering", "mixer-exposure",
                "dust-zero-transfer", "ransomware", "scam-network", "stolen-funds", "suspicious-exchange-withdrawal"}
    assert {p["id"] for p in playbooks.PLAYBOOKS} == required
    for p in playbooks.PLAYBOOKS:
        for key in ("objective", "required_information", "workflow", "relevant_tools", "evidence_checklist",
                    "known_limitations", "findings_template"):
            assert p[key], (p["id"], key)


def test_playbook_api_and_add_to_case():
    from app.auth import initialize_auth_store
    from app.case_management import initialize_case_store
    initialize_auth_store()
    initialize_case_store()
    client = TestClient(app)
    assert len(client.get("/api/v1/intel/playbooks").json()["items"]) == 10
    assert client.get("/api/v1/intel/playbooks/ransomware").json()["title"] == "Ransomware"
    assert client.get("/api/v1/intel/playbooks/nope").status_code == 404
    case = client.post("/api/v1/cases", json={"title": "Approval phishing victim"}).json()
    added = client.post(f"/api/v1/intel/playbooks/approval-phishing/cases/{case['id']}")
    assert added.status_code == 201, added.text
    detail = client.get(f"/api/v1/cases/{case['id']}").json()
    assert detail["notes"][0]["body"].startswith("PLAYBOOK: Approval phishing")
    assert "[ ] Approval transaction hash and spender address" in detail["notes"][0]["body"]
    assert any(e["event_type"] == "playbook_added" for e in detail["events"])
    # Investigators cannot attach playbooks to cases they do not own or are not assigned.
    app.dependency_overrides[get_current_user] = lambda: {"id": "inv-9", "email": "inv9@example.test", "role": "investigator",
                                                          "tenant_id": "default", "is_active": True}
    assert client.post(f"/api/v1/intel/playbooks/ransomware/cases/{case['id']}").status_code == 404
