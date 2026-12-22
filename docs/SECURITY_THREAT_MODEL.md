# AMLPro security threat model (S1.15.01)

Draft for review under #144. This covers screening inputs, investigation cases and
evidence leaving the service. The [coverage map](roadmap/FUTURE_THREAT_FEATURE_COVERAGE.md)
calls for misuse, injection and tenant isolation tests. See the [internal review](SECURITY_REVIEW.md)
for historical findings. Neither document establishes production assurance.

## Data flow and trust

Public callers submit addresses and transaction identifiers to screening. External
providers supply observations and sanctions records. Both inputs are untrusted.
An authenticated investigator can attach findings to a case. The API must derive
identity and tenant from the authenticated context before reading or writing the
case store. Reports, backups and model requests cross separate disclosure boundaries.
Protect case confidentiality, evidence provenance, audit integrity and availability
of screening. A public blockchain identifier can reveal private investigative
interest when paired with a case or user.

## Threats and review decisions

| Boundary and abuse | Impact and priority | Required control and verification |
| --- | --- | --- |
| Investigator guesses a case ID or uses elevated privileges across tenants | Critical case disclosure or alteration | Require tenant match even for administrators, then check case access. Return the same 404 as an absent case and audit denied access. Test both read and edit paths in ensure_case. |
| Contributor supplies an executable evidence link or embeds private parameters | High risk of script execution or disclosure | EvidenceCreate restricts source links to HTTP(S) hosts without user information, query or fragment. Missing provenance stays unknown. Render as untrusted text and review export encoding separately. URL validation grants no permission to fetch. |
| Compromised provider delivers hostile XML or incomplete screening results | High risk of resource exhaustion or false clearance | Reject entity declarations in parse_sdn_xml. Preserve source, time and limitations. Treat timeout, quota exhaustion, stale snapshots and truncated pages as incomplete coverage. Verify refresh and UI behavior separately. |
| Public client submits unbounded screening work | High availability risk | Bound input, per-client quotas, provider retries and pagination. Review exhaustion behavior with synthetic limits before release. |
| Operator imports an unreviewed component or copies restricted data to a new destination | High risk of tampering or unauthorized disclosure | Review pinned artifacts and transitive SBOM. Check source-specific rights before storage, cache, display, export, redistribution, backup, retention and AI use. Block unknown rights. Code licences cannot establish data rights. |
| Untrusted evidence contains instructions for an assistant | High risk of disclosure or unauthorized action | Treat content as data. Recheck tenant and allowed fields before model transfer. Keep action authorization outside model output. AI permission review belongs to S1.17. |

## Evidence and residual risk

From backend, run `python -m pytest -q tests/test_security_threat_model.py`
for case authorization, denial logging and evidence validation, and separately
`python -m pytest -q tests/test_sanctions_xml_safety.py` for XML parsing.
These fixtures exercise selected backend controls only. Reviewers must still
check route authentication, rendering, provider failure handling and egress
policy against deployment configuration. S1.15 inventory and rights review
remain incomplete. External review and production verification are pending.
