import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from master_progress import build, markdown


class ProgressTests(unittest.TestCase):
    def test_completion_requires_matching_head_and_mapped_issue_acceptance(self):
        register = json.loads((ROOT / "phase_b_project_tasks.json").read_text(encoding="utf-8"))
        checkpoint = json.loads((ROOT / "phase_b_recovery.json").read_text(encoding="utf-8"))
        prefix = "https://github.com/mukesh-AmlPro/crypto-investigation-engine/"
        head = "a" * 40
        proof = {"implementation": prefix + "commit/" + head, "tests": prefix + "actions/runs/4",
                 "tested_head": "b" * 40, "test_result": "success", "merged_head": head,
                 "merge": prefix + "commit/" + "c" * 40, "acceptance_verified": True,
                 "acceptance": prefix + "issues/999#issuecomment-1"}
        def result():
            return build(register, checkpoint, checkpoint["main_sha"], {"A01": proof})["tasks"]["A01"]
        self.assertFalse(result()["tested"])
        proof["tested_head"] = head
        self.assertTrue(result()["integrated"])
        self.assertFalse(result()["accepted"])
        issue = next(item["issue"] for item in register if item["id"] == "A01")
        proof["acceptance"] = prefix + f"issues/{issue}#issuecomment-1"
        self.assertTrue(result()["accepted"])
        self.assertIn(proof["acceptance"], result()["evidence"])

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


    def test_each_group_reports_its_highest_ranked_eligible_task(self):
        register = json.loads((ROOT / "phase_b_project_tasks.json").read_text(encoding="utf-8"))
        checkpoint = json.loads((ROOT / "phase_b_recovery.json").read_text(encoding="utf-8"))
        checkpoint["slices"] = [
            {"id": "audit-refresh", "task": "A01", "state": "In Progress", "next_action": "Verify audit"},
            {"id": "monitor-refresh", "task": "A15", "state": "Ready", "next_action": "Verify monitoring"},
        ]
        report = build(register, checkpoint, checkpoint["main_sha"])
        self.assertEqual(report["next"]["id"], "audit-refresh")
        self.assertEqual(report["milestones"][0]["current"], ["audit-refresh"])
        self.assertEqual(report["milestones"][9]["next"], "monitor-refresh")
        self.assertEqual(next(group for group in report["modules"] if group["name"] == "AMLPro Monitor")["next"],
                         "monitor-refresh")
        self.assertIn("Pending % | Current | Next eligible", markdown(report))
        self.assertIn("audit-refresh | audit-refresh", markdown(report))


if __name__ == "__main__":
    unittest.main()
