"""ROADMAP.md must be generated from docs/roadmap/roadmap.json, and evidence paths must exist."""
import glob
import json
import importlib.util
import re
from pathlib import Path

import pytest
import subprocess

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("roadmap", ROOT / "scripts" / "roadmap.py")
roadmap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(roadmap)

checkpoint_spec = importlib.util.spec_from_file_location(
    "record_roadmap_checkpoint", ROOT / "scripts" / "record_roadmap_checkpoint.py"
)
checkpoint_recorder = importlib.util.module_from_spec(checkpoint_spec)
checkpoint_spec.loader.exec_module(checkpoint_recorder)


def test_roadmap_md_is_in_sync_with_the_json():
    assert (ROOT / "ROADMAP.md").read_text(encoding="utf-8") == roadmap.render(roadmap.load()), \
        "Run: python scripts/roadmap.py"


def test_multiline_next_steps_keep_their_parent_and_subtask_cells():
    data = roadmap.load()
    parent = next(i for group in data["sections"] for i in group["items"] if i.get("subtasks"))
    child = parent["subtasks"][0]
    parent["next"] = "Review sources\r\nConfirm | scope\nCheck evidence"
    child["next"] = "Inspect\rVerify"
    lines = roadmap.render(data).splitlines()
    for item, expected in [(parent, "Review sources<br>Confirm / scope<br>Check evidence"),
                           (child, "Inspect<br>Verify")]:
        row, = [line for line in lines if line.startswith(f"| {item['id']} |")]
        assert row.count("|") == 9
        assert row.split("|")[7].strip() == expected
    assert parent["next"].startswith("Review sources\r\n")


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
    registered = {row["id"]: row for row in matrix["registered_scope"]["entries"]}
    assert (matrix["registered_scope"]["item_count"], matrix["registered_scope"]["subtask_count"],
            matrix["registered_scope"]["total"]) == (213, 349, 562)  # +S7.21.14 to .19 (owner order of the two reports 2027-01-02), +S3.18.02, S10.8.02 (requirements audit 2027-01-01)
    assert registered["S12.16.02"]["status"] == "IN PROGRESS"
    assert registered["S12.16.02"]["evidence_present"] is True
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


def test_release_register_explains_each_outstanding_requirement():
    data = roadmap.load()
    item = next(i for s in data["sections"] for i in s["items"] if i["id"] == "S12.3")
    for status, evidence, reasons in [
        ("TESTING", "  ", ["Status is not ACCEPTED", "Missing evidence"]),
        ("ACCEPTED", "\u2014", ["Missing evidence"]),
        ("TESTING", "Fixture", ["Status is not ACCEPTED"]),
        ("ACCEPTED", "Fixture", []),
    ]:
        item.update(status=status, evidence=evidence)
        report = roadmap.release_readiness(data)
        assert len(report["records"]) == 14
        row = next(r for r in report["records"] if r["id"] == item["id"])
        assert row["gap_reasons"] == reasons
        assert row["acceptance_recorded"] == (not reasons)
        assert (item["id"] in report["outstanding_evidence"]) == bool(reasons)


def test_verified_checkpoint_updates_evidence_and_progress_without_changing_status():
    data = roadmap.load()
    task = next(item for section in data["sections"] for item in section["items"] if item["id"] == "S2.8")
    original_status = task["status"]
    original_summary = roadmap.progress_summary(data)
    commit = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    checkpoint = {
        "checkpoint_id": "test-roadmap-sync-001",
        "task_id": task["id"],
        "commit_sha": commit,
        "summary": "Verified focused task checkpoint.",
        "tests": [{"command": "pytest focused", "exit_code": 0}],
        "ci": {"status": "not_run", "reason": "Local unit test fixture."},
    }
    assert checkpoint_recorder.validate_checkpoint(checkpoint, ROOT) == checkpoint
    assert checkpoint_recorder.record(checkpoint, data) is True
    assert checkpoint_recorder.record(checkpoint, data) is False
    assert task["status"] == original_status
    # Recording moves the register's "updated" date to today (UTC); every other progress figure must stay the same.
    today = task["verified_checkpoints"][0]["verified_at"][:10]
    assert roadmap.progress_summary(data) == {**original_summary, "updated": today}
    assert len(task["verified_checkpoints"]) == 1
    assert task["verified_checkpoints"][0]["commit_sha"] == commit
    assert "S2.8 - " in roadmap.render_master_progress(data)
    assert commit[:12] in roadmap.render_master_progress(data)
    assert "Checkpoint " in next(line for line in roadmap.render(data).splitlines() if line.startswith("| S2.8 |"))


def test_checkpoint_rejects_unverified_or_unscoped_evidence():
    data = roadmap.load()
    commit = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    checkpoint = {
        "checkpoint_id": "test-roadmap-sync-002",
        "task_id": "S2.8",
        "commit_sha": commit,
        "summary": "Test checkpoint.",
        "tests": [{"command": "pytest focused", "exit_code": 1}],
        "ci": {"status": "not_run", "reason": "Local fixture."},
    }
    with pytest.raises(ValueError, match="exit_code 0"):
        checkpoint_recorder.validate_checkpoint(checkpoint, ROOT)
    checkpoint["tests"][0]["exit_code"] = 0
    checkpoint["task_id"] = "S99.99"
    assert checkpoint_recorder.validate_checkpoint(checkpoint, ROOT) == checkpoint
    with pytest.raises(ValueError, match="unknown roadmap task ID"):
        checkpoint_recorder.record(checkpoint, data)


def test_checkpoint_requires_exact_head_ci_runs_and_all_pass_for_success():
    commit = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    checkpoint = {
        "checkpoint_id": "test-roadmap-sync-003",
        "task_id": "S2.8",
        "commit_sha": commit,
        "summary": "CI validation fixture.",
        "tests": [{"command": "pytest focused", "exit_code": 0}],
        "ci": {
            "status": "success",
            "workflow_runs": [{
                "name": "backend",
                "status": "success",
                "commit_sha": commit,
                "run_url": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/123",
            }],
        },
    }
    assert checkpoint_recorder.validate_checkpoint(checkpoint, ROOT) == checkpoint
    checkpoint["ci"]["workflow_runs"][0]["commit_sha"] = "0" * 40
    with pytest.raises(ValueError, match="matching commit SHA"):
        checkpoint_recorder.validate_checkpoint(checkpoint, ROOT)
    checkpoint["ci"]["workflow_runs"][0]["commit_sha"] = commit
    checkpoint["ci"]["workflow_runs"][0]["status"] = "pending"
    with pytest.raises(ValueError, match="all recorded workflows passed"):
        checkpoint_recorder.validate_checkpoint(checkpoint, ROOT)


def test_checkpoint_refreshes_ci_for_same_head_without_duplicate_or_downgrade():
    data = roadmap.load()
    task = next(item for section in data["sections"] for item in section["items"] if item["id"] == "S2.8")
    status = task["status"]
    commit = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    workflows = [
        {"name": name, "status": run_status, "commit_sha": commit,
         "run_url": f"https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/{run_id}"}
        for name, run_status, run_id in (("backend", "in_progress", 101), ("security", "success", 102))
    ]
    checkpoint = {
        "checkpoint_id": "test-roadmap-sync-refresh-001",
        "task_id": task["id"],
        "commit_sha": commit,
        "summary": "CI refresh fixture.",
        "tests": [{"command": "pytest focused", "exit_code": 0}],
        "ci": {"status": "pending", "workflow_runs": workflows},
    }
    checkpoint_recorder.validate_checkpoint(checkpoint, ROOT)
    assert checkpoint_recorder.record(checkpoint, data) is True
    refreshed = json.loads(json.dumps(checkpoint))
    refreshed["ci"]["workflow_runs"][0]["status"] = "success"
    refreshed["ci"]["status"] = "success"
    checkpoint_recorder.validate_checkpoint(refreshed, ROOT)
    assert checkpoint_recorder.record(refreshed, data) is True
    assert checkpoint_recorder.record(refreshed, data) is False
    assert len(task["verified_checkpoints"]) == 1
    assert task["verified_checkpoints"][0]["ci"]["workflow_runs"][0]["status"] == "success"
    assert task["status"] == status
    downgraded = json.loads(json.dumps(refreshed))
    downgraded["ci"]["status"] = "pending"
    downgraded["ci"]["workflow_runs"][0]["status"] = "in_progress"
    with pytest.raises(ValueError, match="terminal CI checkpoint"):
        checkpoint_recorder.record(downgraded, data)
