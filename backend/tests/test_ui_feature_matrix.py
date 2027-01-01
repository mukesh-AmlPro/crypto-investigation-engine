"""S12.21: the feature-level visual tracker is generated from the roadmap and kept current."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_matrix_is_current_and_covers_every_tool_feature():
    r = subprocess.run([sys.executable, str(ROOT / "scripts/ui_feature_matrix.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
    rows = json.loads((ROOT / "docs/roadmap/ui_feature_matrix.json").read_text(encoding="utf-8"))["rows"]
    road = json.loads((ROOT / "docs/roadmap/roadmap.json").read_text(encoding="utf-8"))
    ids = {i["id"] for s in road["sections"] if s["id"] in {f"S{n}" for n in range(3, 11)} for i in s["items"]} | \
          {st["id"] for s in road["sections"] if s["id"] in {f"S{n}" for n in range(3, 11)} for i in s["items"] for st in i.get("subtasks", [])}
    assert {r["id"] for r in rows} == ids
    for r in rows:
        assert r["visualisation"] and r["controls"] and r["data_source"] and r["visual_acceptance"] and 0 <= r["visual_completion_pct"] <= 100
