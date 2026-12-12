"""ROADMAP.md must be generated from docs/roadmap/roadmap.json, and evidence paths must exist."""
import glob
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("roadmap", ROOT / "scripts" / "roadmap.py")
roadmap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(roadmap)


def test_roadmap_md_is_in_sync_with_the_json():
    assert (ROOT / "ROADMAP.md").read_text(encoding="utf-8") == roadmap.render(roadmap.load()), \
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
