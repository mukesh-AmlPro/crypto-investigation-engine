import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from master_progress import build, markdown


class ProgressTests(unittest.TestCase):
    def test_open_prs_and_duplicate_slices_do_not_count_as_accepted(self):
        register = json.loads((ROOT / "phase_b_project_tasks.json").read_text(encoding="utf-8"))
        checkpoint = json.loads((ROOT / "phase_b_recovery.json").read_text(encoding="utf-8"))
        checkpoint["observations"] = {"GitHub Project Board": {
            "status": "Hosted apply verified", "at": "2026-12-08T19:52:21Z",
            "links": ["https://github.com/mukesh-AmlPro/crypto-investigation-engine/actions/runs/1"],
        }}
        report = build(register, checkpoint, checkpoint["main_sha"])
        self.assertEqual((len(report["milestones"]), len(report["modules"]), len(report["sections"])), (13, 8, 8))
        self.assertEqual(len(report["tasks"]), 23)
        self.assertEqual(report["sections"][0]["confirmed"]["status"], "Hosted apply verified")
        self.assertTrue(all(group["completed"] == 0 for group in report["milestones"]))
        for group in report["milestones"]:
            self.assertEqual(group["total"], sum(group[k] for k in ("completed", "pending", "in_progress", "blocked")))
        self.assertIn("M12 Release readiness", markdown(report))


if __name__ == "__main__":
    unittest.main()
