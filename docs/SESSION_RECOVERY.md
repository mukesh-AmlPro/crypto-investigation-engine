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
