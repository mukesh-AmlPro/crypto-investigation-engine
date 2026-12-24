"""The development tools: the tracker merge must never lose or invent an entry, the queue must hide work that waits for somebody."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dev"))
import affected_tests  # noqa: E402
from merge_tracker import merge  # noqa: E402
from next_tasks import queue, waits_for  # noqa: E402

BASE = {"updated": "2026-12-01", "sections": [{"id": "S1", "items": [{"id": "S1.1", "status": "NOT STARTED", "evidence": "", "next": "a"},
                                                                       {"id": "S1.2", "status": "IN PROGRESS", "evidence": "x", "next": "b"}]}]}


def edit(**changes):
    data = copy.deepcopy(BASE)
    for item in data["sections"][0]["items"]:
        item.update(changes.get(item["id"].replace(".", "_"), {}))
    return data


class MergeTracker(unittest.TestCase):
    def test_changes_to_different_entries_are_both_kept(self):
        result, clashes = merge(BASE, edit(S1_1={"status": "CODE COMPLETE"}), edit(S1_2={"evidence": "y"}))
        items = result["sections"][0]["items"]
        self.assertEqual((items[0]["status"], items[1]["evidence"], clashes), ("CODE COMPLETE", "y", []))

    def test_the_same_field_changed_twice_is_named(self):
        _, clashes = merge(BASE, edit(S1_1={"next": "mine"}), edit(S1_1={"next": "theirs"}))
        self.assertEqual(clashes, ["/sections/S1/items/S1.1/next"])

    def test_evidence_added_on_both_sides_is_kept_from_both_but_a_rewrite_is_not_guessed(self):
        result, clashes = merge(BASE, edit(S1_2={"evidence": "x mine"}), edit(S1_2={"evidence": "x theirs"}))
        self.assertEqual((result["sections"][0]["items"][1]["evidence"], clashes), ("x theirs mine", []))
        self.assertEqual(merge(BASE, edit(S1_2={"evidence": "new"}), edit(S1_2={"evidence": "x theirs"}))[1], ["/sections/S1/items/S1.2/evidence"])

    def test_new_entries_of_both_sides_survive_and_a_removed_one_stays_removed(self):
        ours, theirs = copy.deepcopy(BASE), copy.deepcopy(BASE)
        ours["sections"][0]["items"].append({"id": "S1.3", "status": "NOT STARTED"})
        theirs["sections"][0]["items"].append({"id": "S1.4", "status": "NOT STARTED"})
        del theirs["sections"][0]["items"][1]
        result, clashes = merge(BASE, ours, theirs)
        self.assertEqual({i["id"] for i in result["sections"][0]["items"]}, {"S1.1", "S1.3", "S1.4"})
        self.assertEqual(clashes, [])


class Queue(unittest.TestCase):
    def test_work_that_waits_for_somebody_comes_last_with_the_reason(self):
        data = edit(S1_1={"next": "Owner production check"}, S1_2={"next": "Write the parser"})
        rows = queue(data)
        self.assertEqual([(r["id"], r["waits"]) for r in rows], [("S1.2", None), ("S1.1", "owner")])

    def test_the_standard_sentence_of_subtasks_is_not_a_reason_to_wait(self):
        self.assertIsNone(waits_for({"next": "Verify existing implementation; record review and production evidence. Rights and licence."}))


class AffectedTests(unittest.TestCase):
    def test_a_module_selects_its_own_test_and_shared_code_asks_for_everything(self):
        backend, _, everything = affected_tests.select(["backend/app/intel/recipient_check.py"])
        self.assertTrue(any("recipient" in b for b in backend))
        self.assertIsNone(everything)
        self.assertEqual(affected_tests.select(["backend/app/db.py"])[2], "backend/app/db.py")


if __name__ == "__main__":
    unittest.main()
