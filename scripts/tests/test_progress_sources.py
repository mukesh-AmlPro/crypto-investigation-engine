from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from progress_sources import ENDPOINTS, observe


class SourceTests(unittest.TestCase):
    def test_five_bounded_read_only_endpoints_and_issue_filter(self):
        fixtures = [
            {"workflow_runs": [{"id": 2, "name": "CI", "conclusion": None, "status": "queued"}]},
            [{"number": 3, "title": "PR", "state": "open"}],
            [{"number": 4, "title": "Issue", "state": "open"}, {"pull_request": {}}],
            [{"name": "main", "commit": {"sha": "a" * 40}}],
            [{"sha": "a" * 40, "commit": {"message": "Headline\nFull text"}}],
        ]
        calls = []

        def read(request, timeout):
            calls.append((request.get_method(), timeout))
            return BytesIO(json.dumps(fixtures.pop(0)).encode())

        report = observe(read)
        self.assertEqual(set(report), set(ENDPOINTS))
        self.assertEqual(calls, [("GET", 5)] * 5)
        self.assertEqual(len(report["Issues"]["records"]), 1)
        self.assertEqual(report["Commits"]["records"][0]["detail"], "Headline")

    def test_unavailable_source_is_not_reported_as_empty_success(self):
        def read(_request, timeout):
            raise URLError("offline")
        self.assertTrue(all(section["status"].startswith("Unavailable") for section in observe(read).values()))
