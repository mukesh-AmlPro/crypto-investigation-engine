"""What a saved screening result covers, for case evidence and KYT report exports (roadmap S7.21.05).

The screening pages already show an unknown or unfinished result as a warning, never as clean. This module gives the
export surfaces (the KYT report and the case evidence entry) the same rule as one explicit statement, so that a result
copied out of AMLPro cannot be read as "low risk" by someone who never saw the screening page:

- ``finding``: a sanctions, attribution, exposure or review finding was recorded. It is a lead, not proof.
- ``no_direct_match``: the check finished and found no direct match in the data held at screening time. That is not
  low risk and not clearance.
- ``no_direct_match_partial``: no direct match, but the check did not read everything it normally reads (for example the
  address's transactions). Coverage is partial, so the result is unknown beyond what was read.
- ``insufficient``: the check could not be completed. The result is unknown, not low risk.
- ``unrecognized``: the saved value is not a result this version knows (empty, legacy or changed). It is treated as
  unknown, never as clean.

No new score is computed: the statement only explains the saved result.
"""
from app.intel import screening_queue

FINDINGS = frozenset(k for k, v in screening_queue.PRIORITY.items() if v < screening_queue.PRIORITY["Insufficient Data"])
NO_MATCH = "No Direct Match Found"
INSUFFICIENT = "Insufficient Data"

STATEMENTS = {
    "finding": "A finding was recorded at screening time. It is a lead to review, not proof of ownership, control or "
               "intent.",
    "no_direct_match": "The check finished and found no direct match in the data AMLPro held at screening time. This is "
                       "not low risk and not clearance.",
    "no_direct_match_partial": "No direct match was found, but the check was partial: {gap} Coverage beyond what was "
                               "read is unknown, so this is not low risk and not clearance.",
    "insufficient": "The check could not be completed, so the result is unknown. Insufficient Data is not low risk and "
                    "not a clean result.",
    "unrecognized": "The saved result {value} is not a result this version of AMLPro recognises. Treat it as unknown, "
                    "not as clean or low risk.",
}
PARTIAL_GAP = "the address's transactions were not read."


def coverage(status, *, transactions_read: bool | None = None) -> dict:
    """The coverage state and statement for one saved result.

    ``transactions_read`` is given for address screenings only; ``False`` marks a no-match result as partial.
    """
    value = status.strip() if isinstance(status, str) else ""
    if value in FINDINGS:
        state = "finding"
    elif value == INSUFFICIENT:
        state = "insufficient"
    elif value == NO_MATCH:
        state = "no_direct_match_partial" if transactions_read is False else "no_direct_match"
    else:
        state = "unrecognized"
    shown = repr(value[:80]) if value else "(empty)"
    statement = STATEMENTS[state].format(gap=PARTIAL_GAP, value=shown)
    return {"state": state, "known_result": state != "unrecognized", "statement": statement}
