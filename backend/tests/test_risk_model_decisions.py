"""S7.23: running model decisions must survive a bounded history window."""
import sqlite3
import unittest

from app.intel.risk_model_decisions import model_decisions


class RiskModelDecisionHistoryTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE risk_model_activations (
            id INTEGER PRIMARY KEY AUTOINCREMENT, model TEXT NOT NULL, version TEXT NOT NULL,
            status TEXT NOT NULL, note TEXT NOT NULL, decided_by TEXT NOT NULL, decided_at TEXT NOT NULL)""")
        self.running = {"AWRM": "risk-0.5", "ATRM": "tx-risk-0.5"}

    def tearDown(self):
        self.db.close()

    def decision(self, model, version, status="approved"):
        self.db.execute("INSERT INTO risk_model_activations (model, version, status, note, decided_by, decided_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (model, version, status, "TEST FIXTURE", "fixture-admin@example.test", "2026-12-27T00:00:00+00:00"))

    def test_running_decisions_survive_more_than_50_unrelated_decisions(self):
        self.decision("AWRM", "risk-0.5")
        self.decision("ATRM", "tx-risk-0.5", "rejected")
        for n in range(55):
            self.decision("AWRM", f"proposal-{n}")
        history, active = model_decisions(self.db, self.running, show_decider=True)
        self.assertEqual(len(history), 50)
        self.assertFalse(any(row["version"] in self.running.values() for row in history))
        self.assertEqual(active["AWRM"]["status"], "approved")
        self.assertEqual(active["ATRM"]["status"], "rejected")

    def test_latest_decision_wins_for_exact_model_and_version(self):
        self.decision("AWRM", "risk-0.5")
        self.decision("AWRM", "risk-0.5", "retired")
        self.decision("ATRM", "risk-0.5")  # not the running ATRM version
        _, active = model_decisions(self.db, self.running, show_decider=True)
        self.assertEqual(active["AWRM"]["status"], "retired")
        self.assertIsNone(active["ATRM"])

    def test_identity_is_redacted_in_both_history_and_running_decision(self):
        self.decision("AWRM", "risk-0.5")
        history, active = model_decisions(self.db, self.running, show_decider=False)
        self.assertEqual(history[0]["decided_by"], "Super Admin")
        self.assertEqual(active["AWRM"]["decided_by"], "Super Admin")
        admin_history, admin_active = model_decisions(self.db, self.running, show_decider=True)
        self.assertEqual(admin_history[0]["decided_by"], "fixture-admin@example.test")
        self.assertEqual(admin_active["AWRM"]["decided_by"], "fixture-admin@example.test")

    def test_no_decisions_remains_unknown(self):
        history, active = model_decisions(self.db, self.running, show_decider=False)
        self.assertEqual(history, [])
        self.assertEqual(active, {"AWRM": None, "ATRM": None})
