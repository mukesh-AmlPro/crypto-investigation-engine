"""ROADMAP.md must be generated from docs/roadmap/roadmap.json, and evidence paths must exist."""
import glob
import json
import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("roadmap", ROOT / "scripts" / "roadmap.py")
roadmap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(roadmap)


def test_roadmap_md_is_in_sync_with_the_json():
    assert (ROOT / "ROADMAP.md").read_text(encoding="utf-8") == roadmap.render(roadmap.load()), \
        "Run: python scripts/roadmap.py"


def test_master_progress_dashboard_is_generated_from_parent_and_subtask_statuses():
    data = roadmap.load()
    assert data["progress_summary"] == roadmap.progress_summary(data)
    dashboard = roadmap.render_master_progress(data)
    parents = [item for section in data["sections"] for item in section["items"]]
    children = [child for item in parents for child in item.get("subtasks", [])]
    assert f"| Parent tasks | {len(parents)} | {roadmap.percent(parents, data['status_weights']):.2f}% |" in dashboard
    assert f"| Subtasks | {len(children)} | {roadmap.percent(children, data['status_weights']):.2f}% |" in dashboard
    assert "| S13 |" in dashboard
    assert roadmap.MASTER_START in dashboard and roadmap.MASTER_END in dashboard


def test_master_progress_document_is_in_sync_with_roadmap_json():
    current = (ROOT / "docs" / "AMLPRO_MASTER_PROGRESS.md").read_text(encoding="utf-8")
    assert current == roadmap.render_master_document(current, roadmap.load()), \
        "Run: python scripts/roadmap.py"


def test_percentages_come_from_status_weights():
    data = roadmap.load()
    items = [i for s in data["sections"] for i in s["items"]]
    assert roadmap.percent([{"status": "ACCEPTED"}, {"status": "NOT STARTED"}], data["status_weights"]) == 50
    assert 0 <= roadmap.percent(items, data["status_weights"]) <= 100


def test_every_evidence_file_exists():
    for s in roadmap.load()["sections"]:
        for item in s["items"]:
            for ref in re.findall(r"((?:backend/)?tests/[\w*./]+\.py|scripts/tests/[\w.]+\.cjs|docs/[\w./]+\.md)", item.get("evidence", "")):
                pattern = ref if ref.startswith(("scripts", "docs", "backend/")) else "backend/" + ref
                assert glob.glob(str(ROOT / pattern)), f"{item['id']}: {ref} not found"


def test_accepted_items_name_a_production_check():
    for s in roadmap.load()["sections"]:
        for item in s["items"]:
            if item["status"] == "ACCEPTED":
                assert re.search(r"(production|Production|owner).*20\d\d-\d\d-\d\d", item.get("evidence", "")), item["id"]



def test_progress_percentages_use_two_decimal_places():
    data = roadmap.load()
    sample = [{"status": "IN PROGRESS"}] + [{"status": "NOT STARTED"}] * 6
    assert roadmap.percent(sample, data["status_weights"]) == 4.29
    assert roadmap.pct_cell(sample, data["status_weights"]) == "4.29% ░░░░░░░░░░"
    rendered = roadmap.render(data)
    assert "IN PROGRESS = 30.00%" in rendered
    assert "ACCEPTED = 100.00%" in rendered


def test_only_verified_active_task_rows_receive_green_marker():
    data = roadmap.load()
    items = [item for section in data["sections"] for item in section["items"]]
    for item in items:
        item["active_execution"] = {}
    selected = {item["id"]: item for item in items if item["id"] in {"S1.10", "S7.8"}}
    for item in selected.values():
        item["status"] = "IN PROGRESS"
        item["active_execution"] = {
            "agent_active": True,
            "verified_at": "2026-12-12T00:00:00Z",
        }
    active = {item["id"] for item in items if roadmap.is_active(item)}
    assert active == {"S1.10", "S7.8"}

    rendered = roadmap.render(data)
    assert "| S1.10 | v2 | P1 | Retention controls" in rendered
    assert "| **🟢 ACTIVE · IN PROGRESS** |" in next(line for line in rendered.splitlines() if line.startswith("| S1.10 |"))
    assert "| **🟢 ACTIVE · IN PROGRESS** |" in next(line for line in rendered.splitlines() if line.startswith("| S7.8 |"))
    assert "| 🟢 ACTIVE" not in next(line for line in rendered.splitlines() if line.startswith("| S12.8 |"))

    blocked = {"status": "BLOCKED", "active_execution": {"agent_active": True}}
    assert roadmap.is_active(blocked) is False
    accepted = {"status": "ACCEPTED", "active_execution": {"agent_active": True, "verified_at": "2026-12-12T00:00:00Z"}}
    assert roadmap.is_active(accepted) is False
    stale = {"status": "IN PROGRESS", "active_execution": {
        "agent_active": True, "verified_at": "2026-12-12T00:00:00Z", "stale": True,
    }}
    assert roadmap.is_active(stale) is False
    running_workflow = {"status": "TESTING", "active_execution": {
        "agent_active": False, "verified_at": "2026-12-12T00:00:00Z",
        "workflow_runs": [{"status": "in_progress"}],
    }}
    assert roadmap.is_active(running_workflow) is True


def test_execution_matrix_preserves_scope_and_independent_subtask_evidence():
    data = roadmap.load()
    items = {i["id"]: i for section in data["sections"] for i in section["items"]}
    parent = items["S12.16"]
    parent["status"] = "ACCEPTED"
    parent["evidence"] = "Synthetic parent evidence"
    child = next(c for c in parent["subtasks"] if c["id"] == "S12.16.02")
    child.update(status="IN PROGRESS", evidence="Synthetic child fixture")
    matrix = roadmap.acceptance_matrix(data)
    rows = {row["id"]: row for row in matrix["entries"]}
    assert (matrix["item_count"], matrix["subtask_count"]) == (209, 245)
    assert len(rows) == sum(matrix["status_counts"].values()) == 454
    assert rows["S12.16.02"]["parent"] == "S12.16"
    assert rows["S12.16.02"]["status"] == "IN PROGRESS"
    assert rows["S12.16.02"]["evidence"] == "Synthetic child fixture"
    assert rows["S12.16"]["evidence"] == "Synthetic parent evidence"
    assert rows["S12.16"]["parent"] is None
    parent["subtasks"].remove(child)
    with pytest.raises(ValueError, match="Missing execution entry S12.16.02"):
        roadmap.acceptance_matrix(data)


def test_tracker_rejects_duplicate_child_ids_and_unknown_statuses(tmp_path):
    data = roadmap.load()
    parent = next(i for s in data["sections"] for i in s["items"] if i.get("subtasks"))
    child = parent["subtasks"][0]
    path = tmp_path / "roadmap.json"
    child["status"] = "UNVERIFIED"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown status"):
        roadmap.load(path)
    child.update(id=parent["id"], status="TESTING")
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate id"):
        roadmap.load(path)


def test_release_register_distinguishes_evidence_gaps_from_owner_deferrals():
    data = roadmap.load()
    items = {item["id"]: item for section in data["sections"] for item in section["items"]}
    items["S12.7"]["status"] = "TESTING"
    items["S12.3"].update(status="ACCEPTED", evidence="Synthetic acceptance record")
    original = json.dumps(data)
    report = roadmap.release_readiness(data)
    assert json.dumps(data) == original
    recorded = {row["id"] for row in report["records"]}
    assert len(recorded) == len(report["records"])
    assert {"S12.16", "S12.7", "S1.18.05", "S11.7.02", "S13.7.01"} <= recorded
    assert report["owner_deferrals"] == data["deferred"]
    assert not recorded.intersection(item["id"] for item in report["owner_deferrals"])
    assert "S12.7" in report["outstanding_evidence"]
    assert "S12.3" not in report["outstanding_evidence"]
    assert "cannot authorize" in report["scope"]


def test_release_register_requires_both_accepted_status_and_evidence():
    data = roadmap.load()
    item = next(i for s in data["sections"] for i in s["items"] if i["id"] == "S12.3")
    item.update(status="ACCEPTED", evidence="\u2014")
    assert item["id"] in roadmap.release_readiness(data)["outstanding_evidence"]
    item.update(status="TESTING", evidence="Synthetic test fixture")
    assert item["id"] in roadmap.release_readiness(data)["outstanding_evidence"]
