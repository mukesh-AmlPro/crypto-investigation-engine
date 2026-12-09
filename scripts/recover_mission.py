"""Resolve the next AMLPro work item from the repository recovery checkpoint."""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = "https://github.com/mukesh-AmlPro/crypto-investigation-engine/"
SHA = re.compile(r"[0-9a-f]{40}")
TASK_ID = re.compile(r"A\d{2}")
SLICE_ID = re.compile(r"[a-z0-9][a-z0-9-]*")
STATES = {"Backlog", "Ready", "In Progress", "In Review", "QA Testing", "Blocked", "Done"}
ACTIONABLE = {"In Progress": 0, "QA Testing": 1, "Ready": 2}


def validate(register, checkpoint):
    if checkpoint.get("version") != 1 or not SHA.fullmatch(checkpoint.get("main_sha", "")):
        raise ValueError("Recovery checkpoint needs version 1 and a full main commit SHA.")
    tasks = {}
    for task in register:
        key = task["id"]
        if not TASK_ID.fullmatch(key) or key in tasks or task["priority"] not in {"P0", "P1", "P2"}:
            raise ValueError(f"Invalid or duplicate registered task: {key}")
        tasks[key] = task
    slices = {}
    for item in checkpoint["slices"]:
        key = item["id"]
        if not SLICE_ID.fullmatch(key) or key in slices or item["task"] not in tasks or item["state"] not in STATES:
            raise ValueError(f"Invalid or duplicate recovery work item: {key}")
        if item["state"] in ACTIONABLE and not item.get("next_action", "").strip():
            raise ValueError(f"Actionable work item lacks a next action: {key}")
        if item["state"] == "Blocked" and not item.get("blocker", "").strip():
            raise ValueError(f"Blocked work item lacks a reason: {key}")
        evidence = item.get("evidence", [])
        if not isinstance(evidence, list) or any(not isinstance(url, str) or not url.startswith(REPO) for url in evidence):
            raise ValueError(f"Evidence must link to the authorized repository: {key}")
        if item["state"] == "Done":
            paths = [url.removeprefix(REPO) for url in evidence]
            if (item.get("acceptance_verified") is not True
                    or not any(re.fullmatch(r"commit/[0-9a-f]{40}", path) for path in paths)
                    or not any(re.fullmatch(r"actions/runs/\d+(?:/job/\d+)?", path) for path in paths)):
                raise ValueError(f"Done requires verified acceptance, a merge commit and CI: {key}")
        slices[key] = item
    for key, item in slices.items():
        requires = item.get("requires", [])
        if not isinstance(requires, list) or any(dep not in slices for dep in requires):
            raise ValueError(f"Unknown recovery prerequisite: {key}")
    visiting, visited = set(), set()

    def visit(key):
        if key in visiting:
            raise ValueError(f"Circular recovery prerequisite: {key}")
        if key not in visited:
            visiting.add(key)
            for dependency in slices[key].get("requires", []):
                visit(dependency)
            visiting.remove(key)
            visited.add(key)

    for key in slices:
        visit(key)
    return tasks, slices


def recover(register, checkpoint, main_sha):
    tasks, slices = validate(register, checkpoint)
    if not SHA.fullmatch(main_sha):
        raise ValueError("Supply the full verified remote main SHA.")
    if main_sha != checkpoint["main_sha"]:
        return {
            "status": "refresh_required", "checkpoint_main": checkpoint["main_sha"], "current_main": main_sha,
            "next_action": "Reconcile the checkpoint and referenced PRs with current main before selecting work.",
            "candidate": None,
        }
    ready, waiting = [], []
    for key, item in slices.items():
        state = item["state"]
        if state == "Done":
            continue
        task = tasks[item["task"]]
        unmet = [dependency for dependency in item.get("requires", []) if slices[dependency]["state"] != "Done"]
        record = {"id": key, "task": item["task"], "issue": task["issue"], "priority": task["priority"],
                  "state": state, "evidence": item.get("evidence", [])}
        if state in ACTIONABLE and not unmet:
            ready.append({**record, "next_action": item["next_action"]})
        else:
            waiting.append({**record, "waiting_for": unmet, "blocker": item.get("blocker")})
    ready.sort(key=lambda item: (item["priority"], ACTIONABLE[item["state"]], item["id"]))
    waiting.sort(key=lambda item: (item["priority"], item["id"]))
    return {"status": "ready" if ready else "waiting", "current_main": main_sha,
            "candidate": ready[0] if ready else None, "other_actionable": ready[1:], "waiting": waiting}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main-sha", required=True, help="Full current remote main SHA from GitHub.")
    parser.add_argument("--checkpoint", type=Path, default=ROOT / "phase_b_recovery.json")
    args = parser.parse_args()
    try:
        register = json.loads((ROOT / "phase_b_project_tasks.json").read_text(encoding="utf-8"))
        checkpoint = json.loads(args.checkpoint.read_text(encoding="utf-8"))
        result = recover(register, checkpoint, args.main_sha)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"Recovery checkpoint rejected: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 2 if result["status"] == "refresh_required" else 0


if __name__ == "__main__":
    sys.exit(main())
