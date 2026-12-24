# Development tools

They only read the repository, except `merge_tracker.py`, which finishes a stopped merge. No network, no installation.

| Command | Use |
|---|---|
| `python scripts/dev/next_tasks.py` | Next open work from the one tracker, best first. `--all` adds what waits for the owner, rights or people. |
| `python scripts/dev/code_index.py risk trace` | Which modules deal with a subject. `--file PATH` lists its functions, routes, users and tests. |
| `python scripts/dev/affected_tests.py --run` | Tests closest to the change (a median of 17 of 306 backend files over the last 40 merges). Quick feedback only: it can miss effects further away. |
| `scripts/dev/check_all.sh` | Everything, required before each pull request. |
| `git merge origin/main; python scripts/dev/merge_tracker.py` | Finishes a merge that stopped only on tracker pages. Names any entry that both sides changed. |

Working in batches: at most two development agents, each in its own worktree and on separate files, plus one coordinator who reviews,
updates the tracker, runs the full check and opens one pull request for the batch. The owner approves each merge.
