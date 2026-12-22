import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from advisory_changes import compare, MAX_BYTES


class AdvisoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.before = Path(folder.name) / "before.json"
        self.after = Path(folder.name) / "after.json"
        self.url = "https://agency.example/notices/42"
        self.data = dict(url=self.url, title="Fraud warning", body="Call 123",
                         complete=True, observed_at="2026-12-20T00:00:00Z")
        self.before.write_text(json.dumps(self.data))
        self.data["observed_at"] = "2026-12-21T00:00:00Z"

    def check_pair(self, **updates):
        self.after.write_text(json.dumps({**self.data, **updates}))
        return compare(self.url, self.before, self.after)

    def test_revision(self):
        result = self.check_pair(body="Call 456")
        self.assertEqual(result["status"], "changed")
        self.assertEqual(result["changed_fields"], ["body"])
        self.assertNotIn("456", json.dumps(result))
        self.assertEqual(self.check_pair(title="Updated")["changed_fields"], ["title"])

    def test_formatting_only(self):
        self.assertEqual(self.check_pair(body=" Call\n 123 ")["status"], "unchanged")

    def test_unreliable_pair(self):
        for update in (dict(complete=False), dict(complete=1), dict(body=" "),
                       dict(title=None), dict(url=self.url + "0"),
                       dict(observed_at="2026-12-21"),
                       dict(observed_at="2026-12-20T01:00:00+01:00"),
                       dict(observed_at="2026-12-19T00:00:00Z")):
            with self.subTest(update=update):
                self.assertEqual(self.check_pair(**update), {"status": "inconclusive"})

    def test_missing_truncated_or_oversized(self):
        for raw in (None, b"{", b"{}", b" " * (MAX_BYTES + 1)):
            if raw is not None:
                self.after.write_bytes(raw)
            self.assertEqual(compare(self.url, self.before, self.after),
                             {"status": "inconclusive"})
