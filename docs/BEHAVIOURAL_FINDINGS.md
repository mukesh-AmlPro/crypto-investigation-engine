# Behavioural pattern findings

AMLPro behavioural indicators operate on the dated transfer sample supplied to the analysis. A triggered indicator is also returned in `findings` with its rule, calculation, period, transaction-hash references, and limitations.

Each finding labels confidence as `not_assessed` and coverage as `retrieved dated transfer sample only`. Evidence caps are reported with `transactions_truncated`; missing transaction hashes are not guessed from addresses or labels. These deterministic patterns are investigative leads, not attribution, proof of wrongdoing, or a validated risk score.

The existing `indicators` and `triggered` fields remain available for compatibility. A finding is emitted only for a triggered indicator. Pattern transaction links reference the observed transaction identifiers; they do not establish common ownership, intent, or causation.
