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
            for ref in re.findall(r"((?:jarvis/|backend/)?tests/[\w*./]+\.py|scripts/tests/[\w.]+\.cjs|docs/[\w./]+\.md)", item.get("evidence", "")):
                pattern = ref if ref.startswith(("scripts", "docs", "jarvis/", "backend/")) else "backend/" + ref
                assert glob.glob(str(ROOT / pattern)), f"{item['id']}: {ref} not found"


def test_accepted_items_name_a_production_check():
    for s in roadmap.load()["sections"]:
        for item in s["items"]:
            if item["status"] == "ACCEPTED":
                assert re.search(r"(production|Production|owner).*20\d\d-\d\d-\d\d", item.get("evidence", "")), item["id"]
