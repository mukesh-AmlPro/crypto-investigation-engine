#!/usr/bin/env python3
"""Record verified task evidence and refresh every generated roadmap view.

The input JSON has: checkpoint_id, task_id, commit_sha, summary, tests, and ci.
Each test has command and exit_code (0); CI has status and, when applicable,
commit_sha and run_url. This tool never changes task status or acceptance.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import roadmap

SHA = re.compile(r"^[0-9a-f]{40}$")
CI_STATES = {"success", "failure", "pending", "not_run"}
RUN_STATES = {"success", "failure", "pending", "queued", "in_progress"}
RUN_PENDING = {"pending", "queued", "in_progress"}
RUN_URL = re.compile(r"^https://github\.com/[^/]+/[^/]+/actions/runs/\d+$")


def entries(data: dict) -> dict[str, dict]:
    return {
        entry["id"]: entry
        for section in data["sections"]
        for parent in section["items"]
        for entry in (parent, *parent.get("subtasks", []))
    }


def validate_checkpoint(checkpoint: dict, repo: Path) -> dict:
    required = {"checkpoint_id", "task_id", "commit_sha", "summary", "tests", "ci"}
    missing = required - checkpoint.keys()
    if missing:
        raise ValueError(f"checkpoint is missing fields: {', '.join(sorted(missing))}")
    for key in ("checkpoint_id", "task_id", "summary"):
        if not isinstance(checkpoint[key], str) or not checkpoint[key].strip():
            raise ValueError(f"{key} must be a non-empty string")
    sha = checkpoint["commit_sha"]
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise ValueError("commit_sha must be a full 40-character commit SHA")
    exists = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"{sha}^{{commit}}"],
        capture_output=True,
        check=False,
    )
    if exists.returncode:
        raise ValueError(f"commit {sha} is not present in this repository")
    tests = checkpoint["tests"]
    if not isinstance(tests, list) or not tests:
        raise ValueError("tests must contain at least one verified command")
    for test in tests:
        if (not isinstance(test, dict) or not isinstance(test.get("command"), str)
                or not test["command"].strip() or test.get("exit_code") != 0):
            raise ValueError("each test must have a command and exit_code 0")
    ci = checkpoint["ci"]
    if not isinstance(ci, dict) or ci.get("status") not in CI_STATES:
        raise ValueError(f"ci.status must be one of {', '.join(sorted(CI_STATES))}")
    if ci["status"] == "not_run" and not ci.get("reason"):
        raise ValueError("ci.reason is required when hosted CI was not run")
    if ci["status"] != "not_run":
        runs = ci.get("workflow_runs")
        if not isinstance(runs, list) or not runs:
            raise ValueError("CI results must include exact-head workflow_runs")
        for run in runs:
            run_url = run.get("run_url") if isinstance(run, dict) else None
            if (not isinstance(run, dict) or run.get("commit_sha") != sha
                    or run.get("status") not in RUN_STATES or not isinstance(run_url, str)
                    or not RUN_URL.fullmatch(run_url)):
                raise ValueError("each CI workflow must include a valid run URL, status and matching commit SHA")
        if ci["status"] == "success" and any(run["status"] != "success" for run in runs):
            raise ValueError("CI can be marked success only when all recorded workflows passed")
        if ci["status"] == "failure" and not any(run["status"] == "failure" for run in runs):
            raise ValueError("CI can be marked failure only when a recorded workflow failed")
        if ci["status"] == "pending":
            if any(run["status"] == "failure" for run in runs):
                raise ValueError("CI cannot be marked pending when a workflow failed")
            if not any(run["status"] in RUN_PENDING for run in runs):
                raise ValueError("CI can be marked pending only when a workflow is queued or running")
    return checkpoint


def record(checkpoint: dict, data: dict) -> bool:
    task_map = entries(data)
    task_id = checkpoint["task_id"]
    if task_id not in task_map:
        raise ValueError(f"unknown roadmap task ID: {task_id}")
    for task in task_map.values():
        for existing in task.get("verified_checkpoints", []):
            if existing.get("checkpoint_id") != checkpoint["checkpoint_id"]:
                continue
            if task["id"] != task_id:
                raise ValueError("checkpoint_id is already used by another task")
            comparable = ("commit_sha", "summary", "tests", "pull_request", "branch")
            if any(existing.get(key) != checkpoint.get(key) for key in comparable):
                raise ValueError("checkpoint_id already exists with different evidence")
            old_ci = existing.get("ci", {})
            new_ci = checkpoint["ci"]
            if old_ci == new_ci:
                return False
            if old_ci.get("status") not in {"not_run", "pending"}:
                raise ValueError("a terminal CI checkpoint cannot be downgraded or replaced")
            old_runs = old_ci.get("workflow_runs", [])
            new_runs = new_ci.get("workflow_runs", [])
            old_by_name = {run.get("name"): run for run in old_runs}
            new_by_name = {run.get("name"): run for run in new_runs}
            if old_ci.get("status") == "pending" and set(old_by_name) != set(new_by_name):
                raise ValueError("CI refresh must preserve the exact workflow set")
            for name, old_run in old_by_name.items():
                new_run = new_by_name.get(name)
                if not new_run:
                    raise ValueError("CI refresh cannot remove an existing workflow")
                for key in ("commit_sha", "run_url"):
                    if old_run.get(key) != new_run.get(key):
                        raise ValueError("CI refresh must preserve each workflow commit and run URL")
                if old_run.get("status") not in RUN_PENDING and old_run.get("status") != new_run.get("status"):
                    raise ValueError("a terminal workflow result cannot be downgraded or replaced")
            existing["ci"] = new_ci
            existing["verified_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            data["updated"] = existing["verified_at"][:10]
            data["progress_summary"] = roadmap.progress_summary(data)
            return True

    row = {
        "checkpoint_id": checkpoint["checkpoint_id"],
        "verified_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "commit_sha": checkpoint["commit_sha"],
        "summary": checkpoint["summary"].strip(),
        "tests": checkpoint["tests"],
        "ci": checkpoint["ci"],
    }
    for optional in ("pull_request", "branch"):
        if checkpoint.get(optional):
            row[optional] = checkpoint[optional]
    task_map[task_id].setdefault("verified_checkpoints", []).append(row)
    data["updated"] = row["verified_at"][:10]
    data["progress_summary"] = roadmap.progress_summary(data)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path, help="path to a verified checkpoint JSON")
    args = parser.parse_args(argv)
    try:
        checkpoint = json.loads(args.checkpoint.read_text(encoding="utf-8"))
        validate_checkpoint(checkpoint, ROOT)
        data = roadmap.load()
        changed = record(checkpoint, data)
        if changed:
            roadmap.SOURCE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        # The canonical renderer updates ROADMAP.md and the master dashboard in the same operation.
        roadmap.main([])
        if roadmap.main(["--check"]):
            raise RuntimeError("generated roadmap views failed consistency verification")
    except (OSError, ValueError, json.JSONDecodeError, RuntimeError) as exc:
        print(f"Roadmap checkpoint rejected: {exc}", file=sys.stderr)
        return 1
    print("Checkpoint recorded." if changed else "Checkpoint already recorded; views refreshed without duplication.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
