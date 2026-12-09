# AMLPro session recovery

Use the native Codex Goal to carry the M0–M12 completion condition across batches in the active thread. Resume the same thread through Codex, or use `codex resume <SESSION_ID>` when that session exists in the local CLI store. A Goal continues when the thread is idle and the runtime and permissions allow work. The repository checkpoint also supports recovery in a fresh thread when the original session is unavailable. [Codex Goals](https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex) · [Codex CLI session recovery](https://developers.openai.com/codex/cli/reference)

The [milestone register](https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/feature/phase-b-agent-governance/docs/AMLPRO_MILESTONES.md) owns milestone acceptance and the [work register](../scripts/phase_b_project_tasks.json) owns issue mappings and priorities. The [recovery checkpoint](../scripts/phase_b_recovery.json) records executable slices, exact main baselines, known reviews and blockers. It adds no scheduler, paid service, external credential or write access.

## Recover work

1. Verify the repository origin and inspect local edits without changing them. Read the latest milestone and recovery files. Resolve the current remote `main` SHA through GitHub and inspect the referenced PRs and their exact-head CI.
2. Run `python scripts/recover_mission.py --main-sha VERIFIED_REMOTE_MAIN_SHA`. It reports the highest-priority actionable slice, other work, blocked prerequisites and review gates. A changed remote base returns exit code 2 and withholds selection until the checkpoint is reconciled. Read the full output before acting.
3. Continue the selected slice in an isolated branch. If the scope overlaps an active PR, reconcile that PR before making changes. A blocked item should record the specific missing condition. Other actionable work can proceed under the same Goal.
4. After verification, update the checked-in checkpoint with an evidence link and the next independent action or review blocker. Keep slices in review until authorized merge and acceptance. A Done record requires verified acceptance, a merge commit and CI evidence. Confirm these against GitHub before recording Done.

The selector reads files and emits JSON. It never runs instructions from the checkpoint or modifies branches, issues or the Project Board. A waiting queue is a checkpoint state, not evidence that the M0–M12 mission has finished. Protected main merges and production deployment remain owner-authorized.

Run the offline test with `python -m unittest discover -s scripts/tests -p test_mission_recovery.py -v`. It verifies deterministic recovery across independent processes, stale-main rejection, dependency validation and acceptance gates.

## Windows watchdog

The watchdog uses the existing authenticated ChatGPT CLI session and defers task selection to the same repository queue. An OS-held lock allows one scheduled execution at a time and is released when its process exits. A tick ends when the queue is empty or a checkpoint has not advanced. It waits two hours after recognized usage limits and 30 minutes after a failed verification or resume. Its JSON state and event log contain status, queue revision, slice, and retry time. Codex transcripts and credentials are excluded.

From the authorized Windows user's shell, run the PowerShell runner from a stable checkout containing this PR. Use the exact local session ID already associated with the active Goal. The scheduled user must have a supported execution policy for the runner and a valid ChatGPT login. Use one execution host for this Goal to avoid simultaneous turns.

```powershell
.\scripts\amlpro-watchdog.ps1 -Action Install -SessionId <SESSION_ID>
```

The task uses a five-minute trigger and a logon trigger, with `IgnoreNew` and limited privileges. The interactive-token principal can resume after the authorized user signs in following a reboot. The task does not store a Windows password. Use `-Action Stop` to create the emergency marker, disable the task and stop it. Use `-Action Enable` to re-enable the installed task, then clear the marker. If Task Scheduler rejects the request, the marker remains in force. Stop and Enable require no session ID. Run and Install require the saved session ID.

Run `python -m unittest discover -s scripts/tests -p test_amlpro_watchdog.py -v` to verify independent OS lock release after a child process is killed, next-batch selection, usage backoff, emergency stop and CLI argument handling. A real deployment also requires a successful authenticated session resume and Task Scheduler run history showing separate eligible launches.

The managed runner test exercised the native CLI and Windows interfaces. Codex CLI 0.174.0 could report its version and resume options but returned `Error finding codex home` on session resume. PowerShell blocked script execution, Task Scheduler's CIM provider returned `0x80041003` (access denied), and the Git HTTPS origin was unreachable from the shell. Installation and an unattended Windows launch therefore remain unverified. The in-app M0–M12 Goal continued across execution batches independently of the Windows task.
