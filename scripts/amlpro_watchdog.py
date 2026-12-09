"""Run one AMLPro watchdog tick with a verified queue and a persisted Codex session."""
import argparse
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from uuid import UUID

from recover_mission import recover
from master_progress import build as build_progress, markdown
from progress_sources import observe
ORIGINS = {
    "https://github.com/mukesh-amlpro/crypto-investigation-engine",
    "https://github.com/mukesh-amlpro/crypto-investigation-engine.git",
    "git@github.com:mukesh-amlpro/crypto-investigation-engine.git",
}
PROMPT = (
    "Continue the existing AMLPro M0–M12 Goal. Recover current main and the persistent checkpoint "
    "before selecting the next eligible task. Execute independent work, run relevant backend, frontend "
    "and defensive security checks, and publish verified changes on feature branches using existing PRs "
    "where feasible. Persist exact test evidence and the next task. Keep the Goal active until the full "
    "objective is achieved or the established blocked audit passes. Preserve owner approval gates for "
    "main and production, existing user work, security controls, and the zero-additional-cost rule."
)

MAIN = "refs/heads/main"
QUEUE = "refs/heads/feature/mission-session-recovery"
LIMIT = re.compile(r"usage limit|rate.limit|quota.exceeded|too many requests|HTTP 429", re.I)


@contextmanager
def single_instance(path):
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
        else:
            yield True


def runner(repo, args, **kwargs):
    return subprocess.run(args, cwd=repo, capture_output=True, encoding="utf-8",
                          errors="replace", **kwargs)


def git(repo, *args):
    return runner(repo, ["git", *args], check=True, timeout=35).stdout.strip()


def read_queue(repo, directory):
    if git(repo, "remote", "get-url", "origin").lower() not in ORIGINS:
        raise ValueError("Unexpected repository origin")
    refs = dict(line.split()[::-1] for line in git(repo, "ls-remote", "--exit-code", "origin", MAIN, QUEUE).splitlines())
    main, queue = refs[MAIN], refs[QUEUE]
    if not all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in (main, queue)):
        raise ValueError("Unexpected remote ref")
    git(repo, "fetch", "--no-tags", "--no-write-fetch-head", "origin", main, queue)
    register = json.loads(git(repo, "show", f"{main}:scripts/phase_b_project_tasks.json"))
    checkpoint = json.loads(git(repo, "show", f"{queue}:scripts/phase_b_recovery.json"))
    proof_file = directory / "verified-acceptances.json"
    proofs = json.loads(proof_file.read_text(encoding="utf-8")) if proof_file.is_file() else None
    report = build_progress(register, checkpoint, main, proofs)
    source_file = directory / "progress-sources.json"
    if not source_file.exists() or datetime.now(timezone.utc).timestamp() - source_file.stat().st_mtime >= 900:
        staged_sources = source_file.with_suffix(".tmp")
        staged_sources.write_text(json.dumps(observe()) + "\n", encoding="utf-8")
        staged_sources.replace(source_file)
    observations = json.loads(source_file.read_text(encoding="utf-8"))
    for section in report["sections"]:
        section.update(observations.get(section["name"], {}))
    history_file = directory / "events.jsonl"
    if history_file.is_file():
        with history_file.open(encoding="utf-8") as history:
            events = []
            for line in deque(history, maxlen=25):
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and {"at", "status", "slice"} <= entry.keys():
                    events.append({key: entry[key] for key in ("at", "status", "slice")})
            report["history"] = events
    temporary = directory / "master-progress.tmp"
    temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    temporary.replace(directory / "master-progress.json")
    (directory / "AMLPRO_MASTER_PROGRESS.md").write_text(markdown(report), encoding="utf-8")
    return queue, recover(register, checkpoint, main)


def run_codex(repo, session, candidate):
    executable = shutil.which("codex")
    if not executable:
        return "cli_unavailable"
    env = dict(os.environ)
    env.pop("OPENAI_API_KEY", None)
    login = runner(repo, [executable, "login", "status"], env=env, timeout=25)
    if login.returncode or "logged in using chatgpt" not in (login.stdout + login.stderr).lower():
        return "chatgpt_login_unavailable"
    command = [executable, "-s", "workspace-write", "-a", "never", "-c", "model_provider=openai",
               "exec", "resume", "--json", str(session), "-"]
    result = runner(repo, command, env=env, input=PROMPT + "\nVerified next slice: " + candidate["id"])
    records = []
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            records.append(event)
    if result.returncode:
        errors = [record for record in records if record.get("type") in ("error", "turn.failed")]
        return "usage_limited" if LIMIT.search(result.stderr + json.dumps(errors)) else "resume_failed"
    seen_session = any(record.get("type") == "thread.started" and record.get("thread_id") == str(session)
                       for record in records)
    completed = any(record.get("type") == "turn.completed" for record in records)
    return "turn_completed" if seen_session and completed else "resume_unverified"


def tick(repo, directory, session, *, now=None):
    started = now or datetime.now(timezone.utc)
    directory.mkdir(parents=True, exist_ok=True)
    state_file = directory / "state.json"
    event_file = directory / "events.jsonl"
    with single_instance(directory / "watchdog.lock") as acquired:
        if not acquired or (directory / "STOP").exists():
            return "already_running" if not acquired else "stopped"
        state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
        if state.get("retry_at") and started < datetime.fromisoformat(state["retry_at"]):
            return "backoff"
        candidate = None
        fingerprint = None
        queue = None
        try:
            queue, selection = read_queue(repo, directory)
            candidate = selection.get("candidate")
            if candidate:
                fingerprint = hashlib.sha256(json.dumps(
                    [selection.get("current_main"), candidate], sort_keys=True,
                ).encode("utf-8")).hexdigest()
            if not candidate:
                status = selection["status"]
            elif state.get("fingerprint") == fingerprint and state.get("status") == "turn_completed":
                status = "checkpoint_unchanged"
            else:
                status = run_codex(repo, session, candidate)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            status = "verification_failed"
        if status == "checkpoint_unchanged":
            return status
        delay = {"turn_completed": 0, "waiting": 0, "usage_limited": 120,
                 "refresh_required": 30, "resume_failed": 30, "resume_unverified": 30}.get(status, 30)
        finished = now or datetime.now(timezone.utc)
        record = {"at": finished.isoformat(), "status": status, "queue": queue,
                  "fingerprint": fingerprint,
                  "slice": candidate["id"] if candidate else None,
                  "retry_at": (finished + timedelta(minutes=delay)).isoformat()}
        if state.get("status") == status and state.get("queue") == queue and status == "waiting":
            return status
        temporary = state_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(record) + "\n", encoding="utf-8")
        temporary.replace(state_file)
        with event_file.open("a", encoding="utf-8") as events:
            events.write(json.dumps(record) + "\n")
        return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--session-id", required=True, type=UUID)
    args = parser.parse_args()
    try:
        status = tick(args.repo.resolve(), args.state.resolve(), args.session_id)
    except (OSError, ValueError):
        print("AMLPro watchdog could not access its persistent state.", file=sys.stderr)
        return 2
    print(status)
    return int(status in {"verification_failed", "cli_unavailable", "chatgpt_login_unavailable",
                         "resume_failed", "resume_unverified", "refresh_required"})


if __name__ == "__main__":
    sys.exit(main())
