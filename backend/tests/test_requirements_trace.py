"""Requirements reconciliation and the four completion metrics (owner request of 2027-01-01). Synthetic tracker fixtures plus the real files."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("requirements_trace", ROOT / "scripts/requirements_trace.py")
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)

WEIGHTS = {"ACCEPTED": 100, "TESTING": 80, "CODE COMPLETE": 60, "IN PROGRESS": 30, "BLOCKED": 0, "NOT STARTED": 0}


def tracker(**status):
    items = [{"id": f"S3.{n}", "title": f"t{n}", "status": status.get(f"S3.{n}", "ACCEPTED"), "subtasks": []} for n in range(1, 4)]
    return {"updated": "2027-01-01", "status_weights": WEIGHTS, "sections": [{"id": "S3", "items": items}],
            "deferred": [{"id": "S1.9", "title": "review"}]}


def master(reqs, gates=()):
    return {"baseline": {"date": "2026-12-31", "canonical_pct": 69.3, "parents": 3, "task_ids": 3}, "requirements": reqs, "launch_gates": list(gates),
            "classification_rules": [], "competitor_research": {"note": "n"}, "source_document": {"name": "x", "pages": 1, "sha256": "0" * 64}, "extracted_on": "2027-01-01"}


def req(rid, refs, **extra):
    return {"id": rid, "group": "g", "title": rid, "requirement": "r", "acceptance": "a", "task_refs": refs, "priority": "P1", **extra}


def cls(r, t):
    return rt.classify(r, rt.task_index(t))[0]


def test_task_acceptance_alone_is_not_requirement_acceptance():
    t = tracker()
    assert cls(req("A", ["S3.1"]), t) == "Implemented but Unverified"
    assert cls(req("B", ["S3.1"], requirement_evidence="2027-01-01 production check"), t) == "Accepted"


def test_statuses_map_to_classes_and_missing_tasks_are_missing():
    t = tracker(**{"S3.1": "TESTING", "S3.2": "IN PROGRESS", "S3.3": "NOT STARTED"})
    assert cls(req("A", ["S3.1"]), t) == "Implemented but Unverified"
    assert cls(req("B", ["S3.1", "S3.2"]), t) == "Partial"
    assert cls(req("C", ["S3.3"]), t) == "Planned"
    assert cls(req("D", ["S1.9"]), t) == "Deferred"
    assert cls(req("E", []), t) == "Missing" and cls(req("F", ["S9.99"]), t) == "Missing"


def test_a_code_check_overrides_a_finished_task():
    r = req("A", ["S3.1"], assessment={"classification": "Missing", "basis": "no index exists"})
    assert rt.classify(r, rt.task_index(tracker())) == ("Missing", "no index exists")


def test_metrics_keep_denominators_apart_and_launch_is_not_ready_while_a_gate_fails():
    t = tracker(**{"S3.2": "TESTING"})
    m = master([req("A", ["S3.1"]), req("B", []), req("C", ["S3.2"], assessment={"classification": "Not Applicable", "basis": "x"})],
               [{"id": "G1", "title": "review", "checks": ["S1.9"], "evidence_needed": "e", "critical": True},
                {"id": "G2", "title": "tools", "checks": ["SECTION:S3"], "evidence_needed": "e", "critical": True},
                {"id": "G3", "title": "no person screening", "checks": ["NOT_ENABLED:S1.9"], "evidence_needed": "e", "critical": True}])
    out = rt.metrics(m, t)
    assert out["canonical_roadmap_completion"]["pct"] == round((100 + 80 + 100) / 3, 2)
    g = out["granular_feature_coverage"]
    assert (g["numerator"], g["denominator"], g["requirements"]) == (1, 2, 3) and g["pct"] == 50.0 and g["accepted_pct"] == 0.0
    assert out["production_acceptance"]["numerator"] == 2 and out["production_acceptance"]["denominator"] == 3
    launch = out["commercial_launch_readiness"]
    assert (launch["passed"], launch["gates"], launch["ready"]) == (1, 3, False)
    t2 = tracker()
    t2["deferred"] = []
    t2["sections"][0]["items"].append({"id": "S1.9", "title": "review", "status": "ACCEPTED", "subtasks": []})
    assert rt.metrics(master([], m["launch_gates"][:2]), t2)["commercial_launch_readiness"]["ready"] is True


def test_the_real_files_are_consistent_and_honest():
    m, t = rt.load()
    ids = [r["id"] for r in m["requirements"]]
    assert len(ids) == len(set(ids)) and len(ids) >= 190
    assert {f"MR-{n:03d}" for n in range(1, 81)} <= set(ids)
    index = rt.task_index(t)
    unknown = sorted({ref for r in m["requirements"] for ref in r["task_refs"] if ref not in index})
    assert unknown == [], unknown
    out = rt.metrics(m, t)
    assert out["commercial_launch_readiness"]["ready"] is False   # the legal, security and licence gates are open
    assert out["history"]["baseline_canonical_pct"] == 69.3 and out["canonical_roadmap_completion"]["denominator"] == 213
    for r in m["requirements"]:
        if "assessment" in r:
            assert r["assessment"]["classification"] in rt.CLASSES and len(r["assessment"]["basis"]) > 20
    assert rt.main(["--check"]) == 0


def test_the_register_copy_carries_the_metrics():
    data = json.loads((ROOT / "backend/app/release_register.json").read_text(encoding="utf-8"))
    assert set(data["completion_metrics"]) >= {"canonical_roadmap_completion", "granular_feature_coverage", "production_acceptance", "commercial_launch_readiness"}
