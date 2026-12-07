"""Synchronize the canonical AMLPro issues with the authorized user project."""

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


OWNER = "mukesh-AmlPro"
REPO = f"{OWNER}/crypto-investigation-engine"
PROJECT = "https://github.com/users/mukesh-AmlPro/projects/4"
API = "https://api.github.com"
STATES = ("Backlog", "Ready", "In Progress", "In Review", "QA Testing", "Blocked", "Done")
REQUIRED_CHECKS = {
    "test", "syntax", "security-tests", "dependency-audit", "entitlement-tests",
    "Stored XSS (Chromium, real API)",
}
TASK_LINE = re.compile(r"^AMLPro-Tasks:[ \t]*(A\d{2}(?:[ \t]*,[ \t]*A\d{2})*)[ \t]*$", re.MULTILINE)
PROTECTED_STATES = {"Blocked", "QA Testing", "Done"}

PROJECT_QUERY = """
query($after: String) {
  user(login: "mukesh-AmlPro") {
    projectV2(number: 4) {
      id url viewerCanUpdate
      fields(first: 50, after: $after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          ... on ProjectV2FieldCommon { id name dataType }
          ... on ProjectV2SingleSelectField { options { id name } }
        }
      }
    }
  }
}
"""
ITEMS_QUERY = """
query($id: ID!, $after: String, $includeEvidence: Boolean!) {
  node(id: $id) {
    ... on ProjectV2 {
      items(first: 100, after: $after, archivedStates: [ARCHIVED, NOT_ARCHIVED]) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isArchived
          content { ... on Issue { id } ... on DraftIssue { title body } }
          status: fieldValueByName(name: "Status") {
            ... on ProjectV2ItemFieldSingleSelectValue { name }
          }
          evidence: fieldValueByName(name: "AMLPro Evidence") @include(if: $includeEvidence) {
            ... on ProjectV2ItemFieldTextValue { text }
          }
        }
      }
    }
  }
}
"""
ADD_ITEM = """
mutation($project: ID!, $issue: ID!) {
  addProjectV2ItemById(input: {projectId: $project, contentId: $issue}) {
    item { id }
  }
}
"""
SET_FIELD = """
mutation($project: ID!, $item: ID!, $field: ID!, $value: ProjectV2FieldValue!) {
  updateProjectV2ItemFieldValue(input: {
    projectId: $project, itemId: $item, fieldId: $field, value: $value
  }) { projectV2Item { id } }
}
"""


class SyncError(RuntimeError):
    pass


def api_json(path, token, operation, payload=None):
    request = Request(
        API + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "Content-Type": "application/json", "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        raise SyncError(f"{operation}: GitHub HTTP {exc.code}.") from None
    except (URLError, TimeoutError, ValueError):
        raise SyncError(f"{operation}: GitHub response unavailable or invalid.") from None


class ProjectClient:
    def __init__(self, token):
        self.token = token
        self.include_evidence = False

    def graphql(self, query, operation, **variables):
        result = api_json("/graphql", self.token, operation, {"query": query, "variables": variables})
        if result.get("errors"):
            # GitHub returns actionable errors with HTTP 200; never print request headers,
            # variables, or tokens. Keep the diagnostic short and redact PAT-shaped text.
            details = []
            for error in result["errors"][:3]:
                kind = self.redact(error.get("type") or "GraphQL error")
                message = self.redact(error.get("message") or "No error message supplied")
                details.append(f"{kind}: {message}")
            raise SyncError(f"{operation}: GitHub GraphQL error: {'; '.join(details)}. "
                            "Verify project token permissions and project ownership.")
        return result["data"]

    def redact(self, value):
        text = str(value)
        if self.token:
            text = text.replace(self.token, "[redacted]")
        text = re.sub(r"(?i)\b(?:github_pat_|gh[pousr]_)[a-z0-9_]+", "[redacted]", text)
        return re.sub(r"[\s\x00-\x1f\x7f]+", " ", text).strip()[:300]

    def project(self):
        fields = {}
        after = None
        while True:
            data = self.graphql(PROJECT_QUERY, "Read Project 4", after=after)
            project = (data.get("user") or {}).get("projectV2")
            if not project or project["url"].lower() != PROJECT.lower():
                raise SyncError("Project 4 could not be read. The token needs read:project and access to this project.")
            page = project["fields"]
            fields.update((field["name"], field) for field in page["nodes"] if field and field.get("name"))
            if not page["pageInfo"]["hasNextPage"]:
                break
            after = page["pageInfo"]["endCursor"]
        evidence = fields.get("AMLPro Evidence")
        self.include_evidence = bool(evidence and evidence.get("dataType") == "TEXT")
        return {"id": project["id"], "viewerCanUpdate": project["viewerCanUpdate"],
                "status": fields.get("Status"), "evidence": evidence}

    def items(self, project):
        after = None
        while True:
            data = self.graphql(ITEMS_QUERY, "Read project items", id=project, after=after,
                                includeEvidence=self.include_evidence)
            page = data["node"]["items"]
            yield from page["nodes"]
            if not page["pageInfo"]["hasNextPage"]:
                return
            after = page["pageInfo"]["endCursor"]

    def add(self, project, issue):
        return self.graphql(ADD_ITEM, "Add existing issue to Project 4", project=project,
                            issue=issue)["addProjectV2ItemById"]["item"]["id"]

    def set_field(self, project, item, field, value):
        data = self.graphql(SET_FIELD, "Write Project 4 field (requires project scope and edit access)",
                            project=project, item=item, field=field, value=value)
        if data["updateProjectV2ItemFieldValue"]["projectV2Item"]["id"] != item:
            raise SyncError("GitHub did not acknowledge the target project item.")


def rest(path, token):
    return api_json(f"/repos/{REPO}{path}", token, f"Read repository {path}")


def paginated(path, token, key=None):
    separator = "&" if "?" in path else "?"
    page = 1
    while True:
        result = rest(f"{path}{separator}per_page=100&page={page}", token)
        rows = result[key] if key else result
        yield from rows
        if len(rows) < 100:
            return
        page += 1


def task_ids(body):
    return {task.strip() for line in TASK_LINE.findall(body or "") for task in line.split(",")}


def pr_evidence(pull, token):
    sha = pull["head"]["sha"]
    checks = list(paginated(f"/commits/{sha}/check-runs?filter=latest", token, "check_runs"))
    latest = {}
    for check in sorted(checks, key=lambda c: c["id"]):
        if check["app"]["slug"] == "github-actions" and check["head_sha"] == sha:
            latest[check["name"]] = check["conclusion"]
    passed = {name for name, conclusion in latest.items() if conclusion == "success"}
    run_links = sorted({c["details_url"].split("/job/")[0] for c in checks
                        if (c.get("details_url") or "").startswith(f"https://github.com/{REPO}/actions/runs/")})
    return REQUIRED_CHECKS <= passed, run_links


def approved(pull, token):
    decisions = {}
    for review in paginated(f"/pulls/{pull['number']}/reviews", token):
        if review["user"] and review["state"] in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
            decisions[review["user"]["login"]] = review
    return any(r["state"] == "APPROVED" and r["commit_id"] == pull["head"]["sha"]
               for r in decisions.values())


def task_status(task, issue, pulls, review_and_ci):
    if any(p["state"] == "open" and not p["draft"] for p in pulls):
        return "In Review"
    if any(p["state"] == "open" for p in pulls):
        return "In Progress"
    if pulls and all(p.get("merged_at") for p in pulls):
        accepted = any(label["name"] == "phase-b-accepted" for label in issue["labels"])
        if issue["state"] == "closed" and accepted and all(review_and_ci(p) for p in pulls):
            return "Done"
        return "In Review"
    return task["baseline"]


def group_status(statuses):
    distinct = set(statuses)
    if len(distinct) == 1:
        return statuses[0]
    if distinct & {"Done", "In Review", "In Progress", "QA Testing"}:
        return "In Progress"
    return "Ready" if "Ready" in distinct else "Backlog"


def index_items(items):
    issues, drafts = defaultdict(list), []
    for item in items:
        content = item.get("content") or {}
        if content.get("id"):
            issues[content["id"]].append(item)
        elif "title" in content and not item["isArchived"]:
            drafts.append(content)
    return issues, drafts


def duplicate_draft(drafts, issue, tasks):
    task_names = {task["id"] for task in tasks}
    return any(d["title"].strip().casefold() == issue["title"].strip().casefold()
               or re.search(r"(?m)^AMLPro-Tasks:", d.get("body") or "") and task_ids(d["body"]) & task_names
               or task_names & set(re.findall(r"\bA\d{2}\b", d["title"]))
               for d in drafts)


def report(text):
    print(text)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as file:
            file.write(text + "\n")


def synchronize(client, token, tasks, apply):
    project = client.project()
    if apply and not project["viewerCanUpdate"]:
        raise SyncError("Project 4 is readable, but this token cannot update it. Apply requires project scope and edit access.")
    options = {o["name"]: o["id"] for o in (project.get("status") or {}).get("options", [])}
    missing = set(STATES) - options.keys()
    if missing:
        raise SyncError("Project Status field is missing these options: " + ", ".join(sorted(missing)))
    evidence_field = project.get("evidence") or {}
    if evidence_field.get("dataType") != "TEXT":
        evidence_field = {}
        report("Optional AMLPro Evidence text field unavailable. Evidence links are in this run summary.")
    issues, drafts = index_items(client.items(project["id"]))
    groups = defaultdict(list)
    for task in tasks:
        groups[task["issue"]].append(task)
    active_pulls = list(paginated("/pulls?state=all&sort=updated&direction=desc", token))
    declared = {p["number"]: task_ids(p.get("body")) for p in active_pulls
                if p["head"].get("repo") and p["head"]["repo"]["full_name"].lower() == REPO.lower()
                and p["base"]["ref"] == "main"}
    expected, expected_evidence, blocked = {}, {}, []
    evidence_cache, details = {}, {}
    writes = 0

    def evidence_for(p):
        key = p["head"]["sha"]
        if key not in evidence_cache:
            evidence_cache[key] = pr_evidence(p, token)
        return evidence_cache[key]

    def review_and_ci(p):
        return evidence_for(p)[0] and approved(p, token)

    report(f"## AMLPro Project 4 {'apply' if apply else 'preview'}\n")
    report("| Task | Issue | Evidence-derived status | Pull requests and exact-head evidence |")
    report("|---|---|---|---|")

    plans = []
    for number, group in sorted(groups.items()):
        issue = rest(f"/issues/{number}", token)
        if "pull_request" in issue or issue["number"] != number:
            raise SyncError(f"Canonical issue #{number} did not resolve to a repository issue.")
        statuses, group_pulls = [], {}
        for task in group:
            numbers = set(task["prs"]) | {n for n, ids in declared.items() if task["id"] in ids}
            pulls = []
            for pr_number in sorted(numbers):
                if pr_number not in details:
                    details[pr_number] = rest(f"/pulls/{pr_number}", token)
                pull = details[pr_number]
                if (pull["base"]["repo"]["full_name"].lower() == REPO.lower()
                        and pull["base"]["ref"] == "main"):
                    pulls.append(pull)
            status = task_status(task, issue, pulls, review_and_ci)
            statuses.append(status)
            links = []
            for pull in pulls:
                group_pulls[pull["number"]] = pull
                full_sha = pull["head"]["sha"]
                passed, runs = evidence_for(pull)
                ref = pull["head"]["ref"].replace("|", "").replace("`", "").replace("\n", "")
                links.append(f"[#{pull['number']}]({pull['html_url']}) `{ref}` "
                             f"[{full_sha[:12]}](https://github.com/{REPO}/commit/{full_sha}) "
                             + (f"[CI]({runs[-1]}) " if runs else "")
                             + ("required checks passed" if passed else "required checks unverified"))
            report(f"| {task['id']} | [#{number}]({issue['html_url']}) | {status} | "
                   f"{', '.join(links) if links else 'No linked PR evidence'} |")
        matches = issues.get(issue["node_id"], [])
        if len(matches) > 1 or (matches and matches[0]["isArchived"]) or (
                not matches and duplicate_draft(drafts, issue, group)):
            blocked.append(number)
            continue
        item = matches[0] if matches else None
        before = (item.get("status") or {}).get("name") if item else None
        status = before if before and (before in PROTECTED_STATES or not group_pulls) else group_status(statuses)
        evidence_parts = []
        for pull in reversed(list(group_pulls.values())):
            _, runs = evidence_for(pull)
            part = f"{pull['html_url']} https://github.com/{REPO}/commit/{pull['head']['sha']}"
            if runs:
                part += f" {runs[-1]}"
            if len(" ".join([*evidence_parts, part])) <= 470:
                evidence_parts.append(part)
        evidence = " ".join(evidence_parts)
        plans.append((issue, item, before, status, evidence))

    report("\n### Board reconciliation\n")
    for issue, item, before, status, evidence in plans:
        number = issue["number"]
        report(f"- #{number}: {before or 'unassigned'} → {status}"
               + (" (new board item)" if not item else ""))
        if not apply:
            continue
        item_id = item["id"] if item else client.add(project["id"], issue["node_id"])
        writes += not item
        if status != before:
            client.set_field(project["id"], item_id, project["status"]["id"],
                             {"singleSelectOptionId": options[status]})
            writes += 1
        current_evidence = (item.get("evidence") or {}).get("text") if item else None
        if evidence_field and evidence and evidence != current_evidence:
            client.set_field(project["id"], item_id, evidence_field["id"], {"text": evidence})
            expected_evidence[item_id] = evidence
            writes += 1
        expected[item_id] = status
    if blocked:
        report(f"Skipped archived items or duplicate candidates for issues: {', '.join(map(str, blocked))}.")
    if apply:
        readback = {item["id"]: item for item in client.items(project["id"])}
        for item_id, status in expected.items():
            item = readback.get(item_id) or {}
            if (item.get("status") or {}).get("name") != status:
                raise SyncError("Project status read-back did not match the expected value.")
            if item_id in expected_evidence and (item.get("evidence") or {}).get("text") != expected_evidence[item_id]:
                raise SyncError("Project evidence read-back did not match the expected value.")
        report(f"Read back {len(expected)} item statuses in Project 4 after {writes} writes.")
        if not writes:
            report("No writes required. This run verified project reads only.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write the plan to the authorized board.")
    args = parser.parse_args()
    project_token = os.getenv("AMLPRO_PROJECT_SYNC_TOKEN")
    repo_token = os.getenv("GITHUB_TOKEN")
    if not project_token or not repo_token:
        report("Blocked: configure AMLPRO_PROJECT_SYNC_TOKEN for Project 4 access. "
               "GitHub requires read:project for reads or project for writes. "
               "The workflow also needs its repository-scoped GITHUB_TOKEN.")
        return 2
    tasks = json.loads(Path(__file__).with_name("phase_b_project_tasks.json").read_text(encoding="utf-8"))
    try:
        synchronize(ProjectClient(project_token), repo_token, tasks, args.apply)
    except SyncError as exc:
        report(f"Synchronization incomplete. {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
