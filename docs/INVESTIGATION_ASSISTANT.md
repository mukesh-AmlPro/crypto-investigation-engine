# Investigation assistant (methodology `assistant-0.1`)

Shown on **Wallet intelligence → Investigation assistant**. It covers master prompt §20 (dust, fake tokens, phishing), §21 (investigation assistant) and the payout-ratio part of §23.

Each lead shows:
- why it was flagged;
- the rule;
- the supporting transactions and the evidence;
- a confidence level with its basis;
- alternative explanations;
- data gaps (partial history, retrieval errors, a sample of fewer than 10 transfers).

Leads guide the investigator. They are **not** findings of fact, and they never claim criminality, ownership or theft.

Every check runs over the **retrieved history sample only**. The list of checks that ran is always shown, so "no lead" is visible as a checked result, not as silence.

| Check | Rule | Confidence | Alternative explanations |
|---|---|---|---|
| `zero_value_transfers` | Token transfer with amount exactly 0 | Medium | Some contracts emit zero-value events normally |
| `address_poisoning` | Counterparty with the same first 4 and last 4 characters as an address this wallet genuinely paid, but a different address | High (zero/tiny or incoming), else Medium | Coincidental match (about 1 in 4 billion per pair for hex) |
| `dust_transfers` | At least 3 incoming transfers with 0 < amount ≤ the asset's dust threshold (table in `app/intel/assistant.py`; unknown assets are never judged) | Low | Exchange sweeps, faucets, airdrops, UTXO change |
| `token_spoofing` | Symbol equals a listed token but the contract differs from the issuer's published contract. Listed: Ethereum USDT/USDC/DAI/WETH/WBTC, TRON USDT, BNB Smart Chain USDT, Polygon USDT. Other networks: not judged | Medium | Bridged or legacy versions with the same symbol |
| `unsolicited_tokens` | At least 3 different non-listed tokens received and never sent | Low (informational) | Airdrops and promotions; unknown ≠ malicious |
| `exchange_deposits` | Outgoing transfer to an address with an `exchange` label | Medium (depends on the label) | Normal exchange use; hot-wallet labels |
| `mixer_interaction` | Transfer with an address with a `mixer` label | Medium (depends on the label) | Privacy use; mislabelled address |
| `repeated_transfers` | Same recipient, asset and exact amount at least 3 times | Low | Salaries, subscriptions, automated payouts |
| `repeated_payout_ratio` | Two-recipient splits (same transaction, or two transfers within 10 minutes) with the same rounded percentage at least 3 times | Medium | Fee splitting by a legitimate service; rounding |
| `possible_laundering_path` | Behaviour indicator `possible_layering` AND an exchange or mixer counterparty | Low | Active trading, market making, treasury moves |

Limitations:
- EVM history from public explorers excludes internal (contract-initiated) native transfers, and some sources skip zero-value native transactions.
- Label-based checks are only as good as the labels imported, with their sources.
- Confidence levels are qualitative and explained per lead. AMLPro does not give a numeric probability.

## Evidence register (methodology `assistant-0.2`, issue #140)

- **Engine:** rules-based. The response carries `engine: {type: "rules", generative_ai: false}` and the page says "Rules-based (not generative AI)". No language model is used.
- **Evidence register:** every retrieved transaction that a finding relies on becomes an evidence record `E<n>`, holding:
  - the chain and transaction hash;
  - the block and timestamp;
  - the provider/source that returned it;
  - the retrieval time (`retrieved_at_basis` says whether this is the retrieval time or the analysis time in the same request).
- **Provenance per finding:** each finding lists its `evidence_ids` and a `provenance` block: network, sources, retrieval time, and coverage (transfers analysed, complete or partial history, more available, provider error).
- **No unsupported statements:** a finding whose supporting transactions are not in the retrieved data is moved to `withheld` with a reason and is not shown as a lead.
- **Failures are not clean results:**
  - `status: "provider_failure"` when the source failed and nothing was retrieved;
  - `status: "no_evidence"` when nothing was retrieved.
  
  Both show a notice instead of "no leads".
