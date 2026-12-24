from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from progress_sources import ENDPOINTS, PRODUCTION, observe, observe_production, scheduled_project_observation


class SourceTests(unittest.TestCase):
    def test_six_bounded_read_only_endpoints_and_issue_filter(self):
        fixtures = [
            {"workflow_runs": [{"id": 2, "name": "CI", "conclusion": None, "status": "queued"}]},
            [{"number": 3, "title": "PR", "state": "open"}],
            [{"number": 4, "title": "Issue", "state": "open"}, {"pull_request": {}}],
            [{"name": "main", "commit": {"sha": "a" * 40}}],
            [{"sha": "a" * 40, "commit": {"message": "Headline\nFull text"}}],
            {"workflow_runs": []},
        ]
        calls = []

        def read(request, timeout):
            if request.full_url.startswith(PRODUCTION):
                raise URLError("public production is offline in this fixture")
            calls.append((request.get_method(), timeout))
            return BytesIO(json.dumps(fixtures.pop(0)).encode())

        report = observe(read)
        self.assertEqual(set(report) - {"Live website and deployment health"}, set(ENDPOINTS))
        self.assertEqual(calls, [("GET", 5)] * 6)
        self.assertEqual(len(report["Issues"]["records"]), 1)
        self.assertEqual(report["Commits"]["records"][0]["detail"], "Headline")

    def test_missing_and_stale_scheduled_runs_have_distinct_states(self):
        now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
        status, records = scheduled_project_observation({"workflow_runs": []}, now)
        self.assertEqual((status, records), ("Unverified · no scheduled run returned", []))
        run = {"id": 45, "created_at": "2026-12-07T09:00:00Z", "conclusion": "success"}
        status, records = scheduled_project_observation({"workflow_runs": [run]}, now)
        self.assertEqual(status, "Stale · scheduled workflow success")
        self.assertTrue(records[0]["url"].endswith("/45"))
        run["created_at"] = "2026-12-08T02:30:00Z"
        self.assertEqual(scheduled_project_observation({"workflow_runs": [run]}, now)[0],
                         "Observed · scheduled workflow success")

    def test_unavailable_source_is_not_reported_as_empty_success(self):
        def read(_request, timeout):
            raise URLError("offline")
        report = observe(read)
        self.assertTrue(all(report[name]["status"].startswith("Unavailable") for name in ENDPOINTS))
        self.assertTrue(report["Live website and deployment health"]["status"].startswith("0/3"))

    def test_rate_limit_stops_github_probes_and_preserves_section_statuses(self):
        calls = []

        def read(request, timeout):
            calls.append(request.full_url)
            if request.full_url.startswith(PRODUCTION):
                raise URLError("production fixture offline")
            raise HTTPError(request.full_url, 429, "rate limited", None, BytesIO())

        report = observe(read)
        self.assertEqual(len([url for url in calls if not url.startswith(PRODUCTION)]), 1)
        self.assertEqual(len([url for url in calls if url.startswith(PRODUCTION)]), 3)
        self.assertEqual(report["GitHub Actions"]["status"], "Unavailable · HTTP 429")
        for name in list(ENDPOINTS)[1:]:
            self.assertEqual(report[name]["status"], "Unavailable · GitHub rate limit reached")

    def test_production_distinguishes_readiness_from_deployment_metadata(self):
        bodies = iter([b'<div class="hf" id="heroFlow">', b'{"status":"healthy"}', b'{"status":"not_ready"}'])

        def read(request, timeout):
            assert request.get_header("Authorization") is None
            response = BytesIO(next(bodies))
            response.geturl = lambda: request.full_url
            return response

        report = observe_production(read)
        self.assertTrue(report["status"].startswith("2/3"))
        self.assertIn("deployment metadata unverified", report["status"])
        self.assertEqual(report["records"][-1]["detail"], "Unverified · unexpected response")
