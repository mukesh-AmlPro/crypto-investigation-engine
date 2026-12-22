<#
AMLPro autonomous worker - run once as the normal Windows user (PowerShell 5.1/7).
Default: local commits only, no pushes/PR creation, no change to main or deployments.
-Publish: optional draft PRs after the owner verifies all branch/PR CI and deploy triggers
and confirms free usage. Never merge or deploy. Requires logged-in Windows, PC awake,
ChatGPT Codex CLI, Git, GitHub CLI, Python 3.10+ and installed repo test dependencies.
-CheckOnly: preflight and self-tests, no scheduled task registration.
Status: Get-Content "$env:LOCALAPPDATA\AMLProCodexRunner\runner-status.json"
Pause: New-Item -ItemType File "$env:LOCALAPPDATA\AMLProCodexRunner\PAUSE" -Force
Resume: Remove-Item "$env:LOCALAPPDATA\AMLProCodexRunner\PAUSE"
Pause applies before the next task; do not force-stop an in-flight Codex process.
Remove schedule: Unregister-ScheduledTask -TaskName 'AMLPro Autonomous Codex Runner' -Confirm:$false
Worktrees and checkpoints intentionally preserved after uninstall.
One task per tick; next tick in five minutes. Limit backoff 15 min to eight hours.
Periodic trigger expires after one year; reinstall to renew.
Only eligible unclaimed implementation tasks are selected; existing PRs, accepted,
blocked or owner-dependent work is skipped. Exact-head CI/review/merge and production
acceptance remain owner-gated. Status JSON is an operational checkpoint, not a second roadmap.
#>
[CmdletBinding()]
param(
  [string]$Repo = 'C:\Users\Admin\crypto-investigation-engine',
  [switch]$Publish,
  [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$TaskName = 'AMLPro Autonomous Codex Runner'
$Root = Join-Path $env:LOCALAPPDATA 'AMLProCodexRunner'
if (!(Test-Path (Join-Path $Repo '.git'))) { throw 'AMLPro repository not found.' }
$Repo = (Resolve-Path $Repo).Path
$git = Get-Command git.exe -ErrorAction Stop
$gh = Get-Command gh.exe -ErrorAction Stop
$codex = Get-Command codex.cmd -ErrorAction SilentlyContinue
if (!$codex) { $codex = Get-Command codex.exe -ErrorAction Stop }
$remote = & $git.Source -C $Repo remote get-url origin
if ($LASTEXITCODE -ne 0 -or $remote -notmatch '^(https://github\.com/|git@github\.com:|ssh://git@github\.com/)mukesh-AmlPro/crypto-investigation-engine(\.git)?/?$') {
  throw 'Unexpected GitHub origin. No installation was made.'
}
$launcher = Get-Command py.exe -ErrorAction SilentlyContinue
if ($launcher) { $python = & $launcher.Source -3 -c 'import sys; print(sys.executable)' }
else { $python = (Get-Command python.exe -ErrorAction Stop).Source }
& $python -c 'import sys; assert sys.version_info >= (3,10)'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.10+ required.' }
$auth = (& $codex.Source login status 2>&1 | Out-String)
if ($LASTEXITCODE -ne 0 -or $auth -notmatch 'logged in (using|with|via) ChatGPT') { throw 'Run codex login using ChatGPT first. API-key mode is not permitted.' }
$helpText = (& $codex.Source exec --help | Out-String)
$resumeHelp = (& $codex.Source exec resume --help | Out-String)
if ($helpText -notmatch '--ignore-user-config' -or $resumeHelp -notmatch '--ignore-user-config' -or $resumeHelp -notmatch '--json') {
  throw 'Installed Codex CLI lacks required unattended safety options. Update via official CLI instructions.'
}
& $gh.Source auth status
if ($LASTEXITCODE -ne 0) { throw 'GitHub CLI auth required (gh auth login). No token needs to be pasted into this script.' }
$EmbeddedRunner = @'
"""AMLPro scheduled worker. Python 3.10+, standard library only."""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

REPO = "mukesh-AmlPro/crypto-investigation-engine"
LIMIT = re.compile(r"usage limit|rate.limit|too many requests|quota|try again at|\b429\b", re.I)
TASK = re.compile(r"^S\d+\.\d+(?:\.\d+)?$")
DENIED = re.compile(r"(^|/)(\.git|\.github|\.codex|\.env[^/]*|AGENTS\.md|.*\.(?:pem|key|pfx|sqlite|db|log))($|/)", re.I)
GUID = re.compile(r"^[0-9a-f-]{36}$", re.I)


def now():
    return dt.datetime.now(dt.timezone.utc)


def atomic(path, value):
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as f:
        json.dump(value, f, indent=2, ensure_ascii=True)
        f.flush()
        os.fsync(f.fileno())
        tmp = f.name
    os.replace(tmp, path)


def load(path, default=None):
    return json.loads(Path(path).read_text(encoding="utf-8-sig")) if Path(path).exists() else default


def backoff(failures):
    return min(480, 15 * 2 ** min(max(failures - 1, 0), 5))


def eligible(roadmap, seen, open_prs):
    result = []
    for section in roadmap["sections"]:
        for parent in section["items"]:
            for item in [parent, *parent.get("subtasks", [])]:
                ident = item["id"]
                if not TASK.fullmatch(ident) or ident in seen:
                    continue
                if item["status"] not in ("NOT STARTED", "IN PROGRESS"):
                    continue
                if item.get("active_execution") or parent.get("active_execution"):
                    continue
                if item is parent and parent.get("subtasks"):
                    continue
                if any(re.search(r"(?<![\w.])" + re.escape(parent["id"]) + r"(?![\w])", p, re.I)
                       for p in open_prs):
                    continue
                if re.search(r"owner approval|owner decision|lawyer review|production check|paid|external security review",
                             str(item.get("next", "")), re.I):
                    continue
                result.append(item)
    return sorted(result, key=lambda x: (str(x.get("priority", "P9")),
                                         x["status"] != "IN PROGRESS", x["id"]))


def cmd(args, cwd, env=None, data=None, timeout=120):
    return subprocess.run(args, cwd=cwd, env=env, input=data, text=True,
                          encoding="utf-8", errors="replace", capture_output=True,
                          timeout=timeout, check=False)


def checked(args, cwd, **kw):
    p = cmd(args, cwd, **kw)
    if p.returncode:
        raise RuntimeError("Command failed: " + str(args[0]) + " (" + str(p.returncode) + ")")
    return p.stdout.strip()


def git(cwd, *args):
    return checked(["git", *args], cwd)


def paths(cwd, base):
    raw = git(cwd, "diff", "--name-only", base, "--")
    untracked = git(cwd, "ls-files", "--others", "--exclude-standard")
    return sorted(set((raw + "\n" + untracked).splitlines()) - {""})


def verify_remote(repo):
    remote = git(repo, "remote", "get-url", "origin")
    push_remote = git(repo, "remote", "get-url", "--push", "origin")
    allowed = re.compile(r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)" +
                         re.escape(REPO) + r"(?:\.git)?/?$", re.I)
    if not allowed.fullmatch(remote) or not allowed.fullmatch(push_remote):
        raise RuntimeError("Unexpected origin or push remote")
    if Path(git(repo, "rev-parse", "--show-toplevel")).resolve() != repo.resolve():
        raise RuntimeError("Not the expected repository root")


def parse_events(output):
    session, complete, failed, messages, tested, ready = None, False, False, [], False, False
    for line in output.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        if e.get("type") == "thread.started" and GUID.fullmatch(str(e.get("thread_id", ""))):
            session = e["thread_id"]
        elif e.get("type") == "item.completed":
            item = e.get("item", {})
            if item.get("type") == "command_execution" and item.get("exit_code") == 0:
                tested |= bool(re.search(r"\bpytest\b|\bnpm (?:run )?test\b|\bnode --test\b|\bunittest\b", str(item.get("command", ""))))
            if item.get("type") == "agent_message":
                ready |= str(item.get("text", "")).strip().startswith("READY_FOR_REVIEW")
        elif e.get("type") == "turn.completed":
            complete = True
        elif e.get("type") in ("turn.failed", "error"):
            failed = True
            messages.append(str(e.get("message", "")) + str(e.get("error", "")))
    return session, complete and not failed, " ".join(messages), tested and ready


def main(config):
    root = Path(config["state_dir"])
    root.mkdir(parents=True, exist_ok=True)
    statefile = root / "checkpoint.json"
    state = load(statefile, {"seen": {}, "failures": 0, "active": None})
    def save(status, delay=0):
        state.update(status=status, updated=now().isoformat(),
                     not_before=(now()+dt.timedelta(minutes=delay)).isoformat())
        atomic(statefile, state)
        # Operational journal, not a second roadmap or acceptance percentage.
        atomic(root / "runner-status.json", {"status": status, "updated": state["updated"],
               "next_retry": state["not_before"], "active": state["active"],
               "local_results": state["seen"], "last_error": state.get("last_error")})
    if (root / "PAUSE").exists():
        return
    if state.get("not_before") and now() < dt.datetime.fromisoformat(state["not_before"]):
        return
    repo = Path(config["repo"])
    env = os.environ.copy()
    for key in list(env):
        if re.search(r"API_KEY|API_TOKEN|AZURE_OPENAI|OPENAI_BASE_URL|OPENAI_API_BASE", key, re.I):
            env.pop(key, None)
    env["GIT_TERMINAL_PROMPT"] = "0"
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    try:
        verify_remote(repo)
        git(repo, "fetch", "--no-tags", "origin", "main:refs/remotes/origin/main")
        base = git(repo, "rev-parse", "origin/main")
        codex = config["codex"]
        flags = ["-c", 'forced_login_method="chatgpt"', "-c", 'model_provider="openai"',
                 "-c", 'approval_policy="never"', "-c", 'sandbox_mode="workspace-write"',
                 "-c", "sandbox_workspace_write.network_access=false",
                 "-c", "mcp_servers={}", "-c", 'shell_environment_policy.inherit="core"',
                 "--ignore-user-config"]
        auth = cmd([codex, "login", "status"], repo, env=env)
        if auth.returncode or not re.search(r"logged in (?:using|with|via) ChatGPT", auth.stdout+auth.stderr, re.I):
            save("LOGIN_REQUIRED_CHATGPT", 60)
            return
        # Ensure concurrent PRs are visible before choosing work; read-only GH access.
        prs = json.loads(checked(["gh", "pr", "list", "-R", REPO, "--state", "open",
                            "--limit", "1000", "--json", "title,headRefName,body,number"], repo, env=env))
        if len(prs) >= 1000:
            raise RuntimeError("PR listing truncated; cannot safely select")
        active = state["active"]
        if not active:
            roadmap = json.loads(git(repo, "show", "origin/main:docs/roadmap/roadmap.json"))
            existing = [f'{x["title"]} {x["headRefName"]} {x.get("body", "")}' for x in prs]
            items = eligible(roadmap, state["seen"], existing)
            if not items:
                save("NO_UNCLAIMED_ELIGIBLE_TASK", 60)
                return
            ident = items[0]["id"]
            # Stable unique branch per task/base; never write to main/shared worktree.
            branch = "automation/amlpro-" + ident.lower() + "-" + base[:10]
            work = root / "worktrees" / branch.split("/")[-1]
            work.parent.mkdir(exist_ok=True)
            active = {"id": ident, "title": items[0]["title"], "base": base,
                      "branch": branch, "work": str(work), "session": None, "attempts": 0}
            state["active"] = active
            save("CLAIMED")
        work = Path(active["work"])
        if active.get("child_pid") and os.name == "nt":
            previous = cmd(["tasklist", "/FI", "PID eq " + str(active["child_pid"]), "/FO", "CSV", "/NH"], repo)
            if re.search(r'","' + str(active["child_pid"]) + r'","', previous.stdout):
                save("PREVIOUS_PROCESS_STILL_ALIVE", 15)
                return
            active.pop("child_pid", None)
        if not work.exists():
            git(repo, "worktree", "add", "-b", active["branch"], str(work), active["base"])
        if git(work, "branch", "--show-current") != active["branch"]:
            raise RuntimeError("Unexpected worktree branch; manual review required")
        head = git(work, "rev-parse", "HEAD")
        if head != active["base"]:
            # Recover a completed commit after a crash only if its identity is recorded.
            if head != active.get("commit"):
                raise RuntimeError("Unexpected HEAD; preserve worktree for review")
        if base != active["base"] and not active.get("commit"):
            state["seen"][active["id"]] = {"status": "BASE_CHANGED_REVIEW_REQUIRED", "work": str(work)}
            state["active"] = None
            save("BASE_CHANGED_WORK_PRESERVED")
            return
        verify_remote(work)
        if not active.get("commit"):
            active["attempts"] += 1
            save("RUNNING")
            prompt = (
                f"Implement ONLY {active['id']}: {active['title']}. Read AGENTS.md, main execution "
                "checkpoint and exact roadmap entry; check dependencies and overlap. If blocked, "
                "report BLOCKED. Preserve all credentials, other work and acceptance evidence. "
                "No network calls, spending, package downloads, git commit/push/merge, deployment, "
                "production or API keys. Do not edit workflow, runner, AGENTS, git or secret files. "
                "Implement minimal focused fix with offline regression tests; run appropriate tests "
                "and python scripts/roadmap.py --check. If changing tracker evidence, only truthful "
                "IN PROGRESS, run generator, never claim merged/accepted. Start your final response with READY_FOR_REVIEW "
                "only when tests pass, otherwise BLOCKED. Include exact tests and remaining limits. "
                "Do not skip task or select a second task.")
            resume = active.get("session")
            args = [codex, "exec"] + (["resume", *flags, "--json", resume, "-"] if resume else
                                     [*flags, "--json", "-"])
            # Persist child identity before waiting, to avoid duplicate work after interruption.
            with subprocess.Popen(args, cwd=work, env=env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                  encoding="utf-8", errors="replace") as child:
                active["child_pid"] = child.pid
                save("RUNNING")
                out_lines, err_lines = [], []
                def read_out():
                    for line in child.stdout:
                        out_lines.append(line)
                        try:
                            event = json.loads(line)
                            thread_id = event.get("thread_id", "")
                            if event.get("type") == "thread.started" and GUID.fullmatch(thread_id):
                                active["session"] = thread_id
                                save("RUNNING")
                        except (ValueError, AttributeError, TypeError):
                            pass
                def read_err():
                    err_lines.extend(child.stderr)
                readers = [threading.Thread(target=read_out, daemon=True),
                           threading.Thread(target=read_err, daemon=True)]
                for reader in readers:
                    reader.start()
                try:
                    child.stdin.write(prompt)
                    child.stdin.close()
                    child.wait(timeout=3600)
                except subprocess.TimeoutExpired:
                    if os.name == "nt":
                        cmd(["taskkill", "/PID", str(child.pid), "/T", "/F"], work)
                    else:
                        child.kill()
                    child.wait(timeout=30)
                    raise
                finally:
                    for reader in readers:
                        reader.join(timeout=15)
                    active.pop("child_pid", None)
                stdout, stderr = "".join(out_lines), "".join(err_lines)
                result = subprocess.CompletedProcess(args, child.returncode, stdout, stderr)
            session, complete, errors, evidence = parse_events(result.stdout)
            if session:
                active["session"] = session
            if LIMIT.search(errors + result.stderr):
                active["attempts"] -= 1
                state["failures"] += 1
                save("USAGE_LIMIT_BACKOFF", backoff(state["failures"]))
                return
            # If the session disappeared, resume from preserved working tree next time.
            if resume and re.search(r"session.*not found|no rollout", errors+result.stderr, re.I):
                active["session"] = None
                save("SESSION_RECOVERY", 15)
                return
            if result.returncode or not complete or not evidence:
                state["failures"] += 1
                if active["attempts"] >= 3:
                    state["seen"][active["id"]] = {"status": "REVIEW_REQUIRED", "work": str(work)}
                    state["active"] = None
                save("UNVERIFIED_WORK_PRESERVED", backoff(state["failures"]))
                return
            changed = paths(work, active["base"])
            if not changed or any(DENIED.search(p) or p.startswith("scripts/amlpro-runner/") or p.startswith('"') for p in changed):
                raise RuntimeError("No changes or protected path changed")
            git(work, "diff", "--check", active["base"])
            checked([sys.executable, "scripts/roadmap.py", "--check"], work, env=env, timeout=120)
            # Only stage validated changes; do not stage ignored files or user checkout.
            git(work, "add", "--", *changed)
            git(work, "diff", "--cached", "--check")
            # Additional conservative guard against accidental key material.
            diff = git(work, "diff", "--cached", "--no-ext-diff")
            if re.search(r"(?m)^\+.*(?:BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY|sk-(?:proj-)?[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9]{24,})", diff):
                raise RuntimeError("Possible credential in staged diff")
            git(work, "commit",
                "-m", f"Implement {active['id']} for review (#144)")
            active["commit"] = git(work, "rev-parse", "HEAD")
            save("LOCAL_COMMIT")
        # Publishing is opt-in; remote CI costs/deploy triggers must be assessed first.
        prnumber = None
        if config.get("publish"):
            branch = active["branch"]
            verify_remote(work)
            remote_head = git(work, "ls-remote", "--heads", "origin", "refs/heads/" + branch)
            if remote_head and remote_head.split()[0] != active["commit"]:
                raise RuntimeError("Remote branch differs; no overwrite")
            if not remote_head:
                git(work, "push", "origin", "HEAD:refs/heads/" + branch)
            matches = [p for p in prs if p["headRefName"] == branch]
            if matches:
                prnumber = matches[0]["number"]
            else:
                prnumber = checked(["gh", "pr", "create", "-R", REPO, "--base", "main",
                                    "--head", branch, "--draft", "--title",
                                    active["id"] + " autonomous implementation (#144)",
                                    "--body", "Local agent reported regression checks; roadmap check passed. "
                                    "Independent verification, exact-head CI, owner review and merge remain required. "
                                    "No production acceptance claimed."], work, env=env)
        state["seen"][active["id"]] = {"status": "DRAFT_PR" if prnumber else "LOCAL_REVIEW",
                                       "commit": active["commit"], "branch": active["branch"],
                                       "work": str(work), "pr": prnumber}
        state["active"] = None
        state["failures"] = 0
        save("NEXT_TASK_PENDING", 0)
    except subprocess.TimeoutExpired:
        state["failures"] += 1
        save("TIMEOUT_WORK_PRESERVED", backoff(state["failures"]))
    except Exception as exc:
        state["failures"] += 1
        # Avoid logging command output or secret-bearing exception arguments.
        if isinstance(exc, RuntimeError):
            state["last_error"] = str(exc)[:200]
        save("SAFE_STOP_" + type(exc).__name__, backoff(state["failures"]))


def entry():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    cfg = load(p.parse_args().config)
    root = Path(cfg["state_dir"])
    root.mkdir(parents=True, exist_ok=True)
    # OS releases lock after crash; Task Scheduler also uses IgnoreNew.
    with (root / "runner.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            if not lock.read(1):
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return
        else:
            import fcntl
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return
        main(cfg)


if __name__ == "__main__":
    entry()
'@
$EmbeddedTests = @'
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import runner

class RunnerTests(unittest.TestCase):
    def test_backoff(self):
        self.assertEqual([runner.backoff(i) for i in range(1,8)], [15,30,60,120,240,480,480])
    def test_atomic_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "state.json"
            runner.atomic(p, {"active": {"id": "S3.1"}})
            runner.atomic(p, {"active": None})
            self.assertEqual(runner.load(p), {"active": None})
            self.assertEqual(len(list(Path(d).iterdir())), 1)
    def test_selection(self):
        data={"sections":[{"items":[
            {"id":"S1.1","title":"done","status":"ACCEPTED"},
            {"id":"S1.2","title":"blocked","status":"BLOCKED"},
            {"id":"S1.3","title":"claimed","status":"IN PROGRESS","active_execution":{"branch":"another"}},
            {"id":"S1.4","title":"pending","status":"NOT STARTED","priority":"P1"},
            {"id":"S1.5","title":"another","status":"IN PROGRESS","priority":"P1"},
            {"id":"S1.6","title":"open","status":"IN PROGRESS"},
            {"id":"S1.7","title":"owner","status":"NOT STARTED","next":"owner approval"},
            {"id":"S1.8","title":"parent","status":"IN PROGRESS","subtasks":[
                {"id":"S1.8.1","title":"child","status":"NOT STARTED","priority":"P2"}]}
        ]}]}
        self.assertEqual([i["id"] for i in runner.eligible(data, {"S1.4":{}}, ["PR S1.6"])], ["S1.5","S1.8.1"])
    def test_events(self):
        events=[{"type":"thread.started","thread_id":"aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"},
                {"type":"item.completed","item":{"type":"command_execution","command":"python -m pytest tests","exit_code":0}},
                {"type":"item.completed","item":{"type":"agent_message","text":"READY_FOR_REVIEW\nTests passed"}},
                {"type":"turn.completed"}]
        self.assertEqual(runner.parse_events("\n".join(map(json.dumps,events)))[1::2], (True,True))
        events.append({"type":"turn.failed","error":{"message":"usage limit"}})
        self.assertFalse(runner.parse_events("\n".join(map(json.dumps,events)))[1])
    def test_backoff_skips_external_commands(self):
        with tempfile.TemporaryDirectory() as d:
            config = {"state_dir": d, "repo": d}
            runner.atomic(Path(d)/"checkpoint.json", {"active":None, "seen":{},
                "failures":1,"not_before": "2099-01-01T00:00:00+00:00"})
            with patch.object(runner, "git") as git:
                runner.main(config)
                git.assert_not_called()
    def test_pause_skips_external_commands(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/"PAUSE").touch()
            with patch.object(runner, "git") as git:
                runner.main({"state_dir":d,"repo":d})
                git.assert_not_called()
    def test_protected(self):
        for p in [".github/workflows/deploy.yml", ".env.local", "private/test.pem", "AGENTS.md"]:
            self.assertTrue(runner.DENIED.search(p),p)
        self.assertFalse(runner.DENIED.search("tests/test_trace.py"))
if __name__ == "__main__":
    unittest.main()
'@
$Temp = Join-Path ([System.IO.Path]::GetTempPath()) ('AMLProRunner-' + [guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $Temp | Out-Null
try {
  $Utf8 = New-Object System.Text.UTF8Encoding($false)
  [System.IO.File]::WriteAllText((Join-Path $Temp 'runner.py'), $EmbeddedRunner, $Utf8)
  [System.IO.File]::WriteAllText((Join-Path $Temp 'test_runner.py'), $EmbeddedTests, $Utf8)
  & $python -m unittest discover -s $Temp -p 'test_runner.py'
  if ($LASTEXITCODE -ne 0) { throw 'Runner self-tests failed.' }
} finally { Remove-Item -LiteralPath $Temp -Recurse -Force }
if ($CheckOnly) { Write-Host 'Preflight and runner self-tests passed. No task installed.'; return }
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing -and $existing.State -eq 'Running') { throw 'Existing runner is running; wait for a safe checkpoint before reinstalling.' }
New-Item -ItemType Directory -Force -Path $Root | Out-Null
[System.IO.File]::WriteAllText((Join-Path $Root 'runner.py'), $EmbeddedRunner, $Utf8)
$config = @{repo=$Repo;state_dir=$Root;codex=$codex.Source;publish=[bool]$Publish}
$config | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $Root 'config.json')
$arguments = '"{0}" --config "{1}"' -f (Join-Path $Root 'runner.py'), (Join-Path $Root 'config.json')
$action = New-ScheduledTaskAction -Execute $python -Argument $arguments -WorkingDirectory $Root
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
# Repeat every 5 minutes for one year, logon trigger recovers after restart.
$periodic = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 365)
$logon = New-ScheduledTaskTrigger -AtLogOn -User $user
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($periodic,$logon) -Principal $principal -Settings $settings -Description 'AMLPro local-only by default; ChatGPT Codex usage limits respected; no production deploy or main merge.' -Force | Out-Null
Start-ScheduledTask -TaskName $TaskName
Get-ScheduledTask -TaskName $TaskName | Select-Object TaskName,State
Write-Host "Status folder: $Root"
Write-Host "Publishing draft PRs enabled: $Publish"
Write-Host 'No further START or NEXT commands required while eligible work is available and Windows is logged in.'
