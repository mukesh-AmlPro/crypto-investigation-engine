import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import recover_mission as recovery


MAIN = "a" * 40
OTHER = "b" * 40
REGISTER = [
    {"id": "A01", "issue": 117, "priority": "P0"},
    {"id": "A02", "issue": 143, "priority": "P1"},
    {"id": "A03", "issue": 144, "priority": "P2"},
]


def item(key, task, state="Ready", **changes):
    return {"id": key, "task": task, "state": state, "next_action": "Verify the scoped change.", **changes}


def checkpoint(*slices):
    return {"version": 1, "main_sha": MAIN, "slices": list(slices)}


class RecoveryTests(unittest.TestCase):
    def test_prioritizes_existing_actionable_work_and_ignores_open_review(self):
        state = checkpoint(
            item("priority-blocked", "A01", "Blocked", blocker="Needs project access"),
            item("review", "A01", "In Review"),
            item("ready", "A02"),
            item("resume", "A02", "In Progress"),
            item("testing", "A02", "QA Testing"),
            item("later", "A03"),
        )
        report = recovery.recover(REGISTER, state, MAIN)
        self.assertEqual("resume", report["candidate"]["id"])
        self.assertEqual(["testing", "ready", "later"], [i["id"] for i in report["other_actionable"]])
        self.assertEqual(["priority-blocked", "review"], [i["id"] for i in report["waiting"]])

    def test_dependents_wait_for_verified_acceptance(self):
        parent = item("parent", "A01", "In Review")
        child = item("child", "A02", requires=["parent"])
        independent = item("independent", "A03")
        report = recovery.recover(REGISTER, checkpoint(parent, child, independent), MAIN)
        self.assertEqual("independent", report["candidate"]["id"])
        self.assertEqual(["parent"], next(i for i in report["waiting"] if i["id"] == "child")["waiting_for"])

        parent.update(state="Done", acceptance_verified=True,
                      evidence=[recovery.REPO + "commit/" + OTHER, recovery.REPO + "actions/runs/4"])
        report = recovery.recover(REGISTER, checkpoint(parent, child, independent), MAIN)
        self.assertEqual("child", report["candidate"]["id"])

    def test_done_requires_explicit_acceptance_and_repository_evidence(self):
        with self.assertRaisesRegex(ValueError, "Done requires"):
            recovery.recover(REGISTER, checkpoint(item("premature", "A01", "Done")), MAIN)
        with self.assertRaisesRegex(ValueError, "authorized repository"):
            recovery.recover(REGISTER, checkpoint(item("bad-source", "A01", evidence=["https://example.test"])), MAIN)

    def test_rejects_duplicate_and_circular_dependencies(self):
        for slices, reason in [
            ([item("one", "A01"), item("one", "A02")], "duplicate"),
            ([item("one", "A01", requires=["absent"])], "Unknown"),
            ([item("one", "A01", requires=["two"]), item("two", "A02", requires=["one"])], "Circular"),
        ]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                recovery.recover(REGISTER, checkpoint(*slices), MAIN)

    def test_empty_queue_is_waiting_and_stale_main_withholds_selection(self):
        self.assertEqual("waiting", recovery.recover(REGISTER, checkpoint(), MAIN)["status"])
        report = recovery.recover(REGISTER, checkpoint(item("ready", "A01")), OTHER)
        self.assertEqual("refresh_required", report["status"])
        self.assertIsNone(report["candidate"])

    def test_independent_process_recovers_same_item_without_writing_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint.json"
            original = json.dumps(checkpoint(item("ready", "A01")))
            path.write_text(original, encoding="utf-8")
            command = [sys.executable, str(recovery.ROOT / "recover_mission.py"), "--checkpoint", str(path), "--main-sha"]
            first = subprocess.run([*command, MAIN], check=True, capture_output=True, text=True).stdout
            second = subprocess.run([*command, MAIN], check=True, capture_output=True, text=True).stdout
            self.assertEqual(first, second)
            self.assertEqual("ready", json.loads(first)["candidate"]["id"])
            self.assertEqual(original, path.read_text(encoding="utf-8"))
            stale = subprocess.run([*command, OTHER], capture_output=True, text=True)
            self.assertEqual(2, stale.returncode)
            self.assertIsNone(json.loads(stale.stdout)["candidate"])


if __name__ == "__main__":
    unittest.main()
