import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import project_sync as sync


def task(task_id="A01", issue=117):
    return {"id": task_id, "issue": issue, "baseline": "Ready", "prs": []}


def project_item(status="Ready", *, archived=False, text=None):
    return {"id": "item", "content": {"id": "ISSUE"}, "isArchived": archived,
            "status": {"name": status}, "evidence": {"text": text}}


class MemoryProject:
    def __init__(self, items=(), acknowledge=True):
        self.rows = list(items)
        self.acknowledge = acknowledge
        self.added = []
        self.updated = []

    def project(self):
        options = [{"name": name, "id": name} for name in sync.STATES]
        return {"id": "project", "viewerCanUpdate": True, "status": {"id": "status", "options": options},
                "evidence": {"id": "evidence", "dataType": "TEXT"}}

    def items(self, _project):
        return iter(self.rows)

    def add(self, _project, issue):
        self.added.append(issue)
        self.rows.append(project_item(None))
        return "item"

    def set_field(self, _project, item, field, value):
        self.updated.append((item, field, value))
        if self.acknowledge:
            if field == "status":
                self.rows[0]["status"] = {"name": value["singleSelectOptionId"]}
            else:
                self.rows[0]["evidence"] = {"text": value["text"]}


class ProjectSyncTests(unittest.TestCase):
    def setUp(self):
        self.issue = {"node_id": "ISSUE", "number": 117, "title": "Enforce main protection", "state": "open",
                      "labels": [], "html_url": f"https://github.com/{sync.REPO}/issues/117"}
        self.pull = {
            "number": 213, "state": "open", "draft": False,
            "body": "AMLPro-Tasks: A01", "html_url": f"https://github.com/{sync.REPO}/pull/213",
            "head": {"sha": "a" * 40, "ref": "test/branch", "repo": {"full_name": sync.REPO}},
            "base": {"ref": "main", "repo": {"full_name": sync.REPO}},
        }

    def reconcile(self, client, apply, pulls=(), tasks=None):
        def rest(path, _token):
            return self.issue if path.startswith("/issues/") else self.pull

        result = StringIO()
        with (patch.object(sync, "paginated", return_value=iter(pulls)),
              patch.object(sync, "rest", side_effect=rest),
              patch.object(sync, "pr_evidence", return_value=(True, [f"https://github.com/{sync.REPO}/actions/runs/7"])),
              patch.dict("os.environ", {"GITHUB_STEP_SUMMARY": ""}),
              redirect_stdout(result)):
            sync.synchronize(client, "fixture-token", tasks or [task()], apply)
        return result.getvalue()

    def test_register_reconciles_all_23_tasks(self):
        register = Path(sync.__file__).with_name("phase_b_project_tasks.json")
        rows = json.loads(register.read_text(encoding="utf-8"))
        self.assertEqual([f"A{i:02}" for i in range(1, 24)], [row["id"] for row in rows])
        self.assertTrue(all(row["baseline"] in sync.STATES
                            and row["dependencies"] and row["acceptance_and_tests"] and row["evidence"]
                            for row in rows))
        self.assertNotIn(136, {row["issue"] for row in rows})

    def test_preview_does_not_write(self):
        client = MemoryProject()
        report = self.reconcile(client, False, [self.pull])
        self.assertIn("In Review", report)
        self.assertIn("test/branch", report)
        self.assertIn("/commit/" + self.pull["head"]["sha"], report)
        self.assertIn("/actions/runs/7", report)
        self.assertEqual(([], []), (client.added, client.updated))

    def test_apply_sets_visible_status_and_evidence_idempotently(self):
        client = MemoryProject()
        self.assertIn("after 3 writes", self.reconcile(client, True, [self.pull]))
        self.assertEqual(["ISSUE"], client.added)
        self.assertEqual("In Review", client.rows[0]["status"]["name"])
        self.assertIn("/actions/runs/7", client.rows[0]["evidence"]["text"])
        self.assertIn("after 0 writes", self.reconcile(client, True, [self.pull]))
        self.assertEqual(2, len(client.updated))

    def test_shared_issue_has_one_card_and_manual_qa_is_preserved(self):
        client = MemoryProject([project_item("QA Testing")])
        tasks = [task(), task("A02")]
        self.reconcile(client, True, [self.pull], tasks)
        self.assertFalse(client.added)
        self.assertEqual("QA Testing", client.rows[0]["status"]["name"])
        self.assertTrue(all(field != "status" for _, field, _ in client.updated))
        self.assertEqual("In Progress", sync.group_status(["Ready", "In Review"]))

    def test_archived_and_duplicate_draft_candidates_are_not_added(self):
        candidates = ([project_item(archived=True)],
                      [{"id": "draft", "isArchived": False, "content": {"title": "Board work A01", "body": ""}}])
        for rows in candidates:
            client = MemoryProject(rows)
            self.assertIn("Skipped archived items or duplicate candidates", self.reconcile(client, True))
            self.assertEqual(([], []), (client.added, client.updated))

    def test_existing_status_without_pr_evidence_stays_unchanged(self):
        client = MemoryProject([project_item("In Progress")])
        self.reconcile(client, True)
        self.assertFalse(client.updated)

    def test_unconfirmed_mutation_fails_read_back(self):
        with self.assertRaisesRegex(sync.SyncError, "status read-back"):
            self.reconcile(MemoryProject(acknowledge=False), True, [self.pull])

    def test_done_requires_explicit_acceptance_review_and_ci(self):
        merged = {**self.pull, "state": "closed", "merged_at": "2026-12-07T00:00:00Z"}
        gate = Mock(return_value=True)
        self.assertEqual("In Review", sync.task_status(task(), self.issue, [merged], gate))
        gate.assert_not_called()
        self.issue.update(state="closed", labels=[{"name": "phase-b-accepted"}])
        gate.return_value = False
        self.assertEqual("In Review", sync.task_status(task(), self.issue, [merged], gate))
        gate.return_value = True
        self.assertEqual("Done", sync.task_status(task(), self.issue, [merged], gate))

    def test_latest_exact_head_check_cannot_be_replaced_by_older_success(self):
        sha = self.pull["head"]["sha"]
        rows = [{"id": i, "name": name, "app": {"slug": "github-actions"}, "head_sha": sha,
                 "conclusion": "success"} for i, name in enumerate(sorted(sync.REQUIRED_CHECKS), 1)]
        rows.append({**rows[0], "id": 20, "conclusion": "failure"})
        rows.append({**rows[0], "id": 21, "head_sha": "b" * 40})
        with patch.object(sync, "paginated", return_value=rows):
            self.assertFalse(sync.pr_evidence(self.pull, "fixture-token")[0])

    def test_graphql_failure_reports_redacted_actionable_error(self):
        reply = {"errors": [{"type": "FORBIDDEN", "message":
                "Resource not accessible by personal access token github_pat_SENSITIVE123\nsecret-token"}]}
        with patch.object(sync, "api_json", return_value=reply):
            with self.assertRaises(sync.SyncError) as exc:
                sync.ProjectClient("secret-token").project()
        self.assertIn("FORBIDDEN", str(exc.exception))
        self.assertIn("Resource not accessible", str(exc.exception))
        self.assertNotIn("SENSITIVE123", str(exc.exception))
        self.assertNotIn("secret-token", str(exc.exception))
        self.assertNotIn("\n", str(exc.exception))

    def test_can_read_project_without_optional_evidence_field_and_can_see_archived_items(self):
        first_page = {"id": "project", "url": sync.PROJECT, "viewerCanUpdate": False,
                      "fields": {"nodes": [{"id": "title", "name": "Title", "dataType": "TITLE"}],
                                 "pageInfo": {"hasNextPage": True, "endCursor": "page2"}}}
        second_page = {**first_page, "fields": {
            "nodes": [{"id": "status", "name": "Status", "dataType": "SINGLE_SELECT", "options": []}],
            "pageInfo": {"hasNextPage": False},
        }}
        client = sync.ProjectClient("fixture-token")
        pages = [{"user": {"projectV2": first_page}}, {"user": {"projectV2": second_page}},
                 {"node": {"items": {"nodes": [project_item(archived=True)],
                                    "pageInfo": {"hasNextPage": False}}}}]
        with patch.object(client, "graphql", side_effect=pages) as graphql:
            project = client.project()
            items = list(client.items(project["id"]))
        self.assertFalse(project["viewerCanUpdate"])
        self.assertIsNone(project["evidence"])
        self.assertEqual("status", project["status"]["id"])
        self.assertEqual("page2", graphql.call_args_list[1].kwargs["after"])
        self.assertIn("archivedStates: [ARCHIVED, NOT_ARCHIVED]", graphql.call_args.args[0])
        self.assertFalse(graphql.call_args.kwargs["includeEvidence"])
        self.assertTrue(items[0]["isArchived"])

    def test_read_only_permission_stops_apply_before_mutation(self):
        class ReadOnlyBoard(MemoryProject):
            def project(self):
                return {**super().project(), "viewerCanUpdate": False}

        client = ReadOnlyBoard()
        self.reconcile(client, False)
        with self.assertRaisesRegex(sync.SyncError, "readable, but this token cannot update"):
            self.reconcile(client, True)
        self.assertEqual(([], []), (client.added, client.updated))

    def test_graphql_error_messages_are_limited_to_three(self):
        reply = {"errors": [{"type": "FORBIDDEN", "message": "unavailable"}] * 5}
        with patch.object(sync, "api_json", return_value=reply):
            with self.assertRaises(sync.SyncError) as exc:
                sync.ProjectClient("secret-token").project()
        self.assertEqual(str(exc.exception).count("FORBIDDEN:"), 3)

    def test_graphql_schema_error_is_not_misreported_as_token_scope(self):
        reply = {"errors": [{"type": "undefinedField", "message":
                "Field 'field' doesn't exist on type 'ProjectV2'"}]}
        with patch.object(sync, "api_json", return_value=reply):
            with self.assertRaisesRegex(sync.SyncError, "undefinedField"):
                sync.ProjectClient("secret-token").project()

    def test_missing_status_option_blocks_before_mutation(self):
        class IncompleteBoard(MemoryProject):
            def project(self):
                data = super().project()
                data["status"]["options"].pop()
                return data

        client = IncompleteBoard()
        with self.assertRaisesRegex(sync.SyncError, "Done"):
            self.reconcile(client, True)
        self.assertEqual(([], []), (client.added, client.updated))


if __name__ == "__main__":
    unittest.main()
