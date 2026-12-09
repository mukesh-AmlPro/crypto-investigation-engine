# Proposed root AGENTS.md

## Scope

- Work only in the authorized AMLPro repository. Verify the workspace, remote, branch, status and current main commit before writing. Preserve owner changes and use a separate checkout for unrelated tasks.
- Build the blockchain investigation product, including blockchain address and transaction sanctions screening, evidence, cases and the public and investigator interfaces. Exclude AMLPro Academy and unrelated compliance products.
- Use original implementations and assets. Review licenses, provider terms, source attribution, confidence and coverage limits for any external data or dependency.

## Authorization

- Phase A is read-only for application code and GitHub state. Record audit evidence, proposal and blockers and stop at the implementation approval gate.
- After explicit approval, use dedicated branches and focused PRs. Never merge, deploy production, bypass branch protection, purchase services, change production credentials or authorize on-chain actions without separate owner authorization.
- Keep secrets out of source, commands, tool output, test artifacts and reports. Prefer isolated fixtures, read-only data-provider calls, and approved ephemeral storage.

## Execution and status

- Continue independent authorized work when another task is blocked. Record the condition, dependency, and evidence.
- Find existing issues, branches, PRs and Project cards before proposing additions. Link tasks to the umbrella tracker and keep one active path per capability.
- Use Backlog → Ready → In Progress → In Review → QA Testing → Done. Use Blocked for unmet dependencies. Done requires acceptance evidence, tests, review and authorized merge.

## Verification

- Record exact commit, command or workflow link, outcome and any environment limits. Distinguish source implementation, fixtures, hosted CI, live provider observations and production verification.
- Exercise feature entry points, negative cases, tenant and role controls, provider error/limit behavior, history and cursor boundaries, and relevant UI flows. Preserve backwards compatibility.
- Publish chain-specific evidence with timestamp, capability, source, scope and limitations. Report bounded queries, empty samples, polling, heuristic attribution and unavailable data explicitly.
- For PRs, compare their head with current main and the declared base. Check CI at the exact head, resolve overlap and dependencies, and keep the owner approval gate visible.
