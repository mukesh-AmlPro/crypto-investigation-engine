# Assistant evidence-gap next steps

The deterministic assistant object returned with the wallet profile now includes `evidence_gaps` and `next_steps`.

Each evidence gap identifies a missing or unverified evidence requirement:

- `history_retrieval_error`: no successful source-attributed history response was available.
- `history_coverage_incomplete`: the provider reported incomplete history or additional pages.
- `history_coverage_unverified`: no history completeness boundary was reported.
- `no_transfer_records`: a query returned no records; this alone does not establish no activity.
- `limited_transfer_sample`: fewer than ten transfers were analyzed, limiting temporal or repeated-pattern assessment.

Each next step has a stable action ID and an `evidence_gap_ids` array that points to the specific gap it addresses. Suggestions are rule-based prompts for the investigator; they are not findings, risk scores, or evidence that an event occurred. No raw opaque cursor or provider error detail is copied into the suggestion text. Existing provider errors remain part of the established coverage provenance response.

The analyzer can emit more than one independent gap. For example, a small sample with an unverified coverage boundary receives separate linked suggestions. A complete history with at least ten analyzed transfers does not receive an automatic next step from these rules. These suggestions do not replace analyst review or independently verify the provider's history claims.

Focused offline tests: `backend/tests/test_assistant_next_steps.py`.
