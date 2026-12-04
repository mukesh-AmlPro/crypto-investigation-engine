# Scam network analysis (master prompt §23) — methodology `scam-network-0.1`

**Investigate → Scam network**: enter 2–10 victim wallets on one network. AMLPro runs a forward trace from each victim, using the same engine and limits as Auto trace.

## What it reports
- **Common destinations**: wallets that received funds from two or more victims. For each, it shows the transaction path from every victim, the wallet's position in the flow (first-hop collector or downstream), labels, sanctions, confidence and alternative explanations.
  - Confidence is **Medium** only for an unlabelled first-hop collector reached by 3 or more victims. Everything else is **Low**.
  - Labelled services (exchange, bridge, DeFi, custodian, merchant) are always Low, because many unrelated people use them.
- **Profit sharing**: for up to 5 common destinations, the assistant's repeated payout split rule (see INVESTIGATION_ASSISTANT.md) is run on their recent history. The report shows the split, the recipients and the transactions.
- **Per-victim summary** and **data gaps**: truncated traces, failed retrievals, and victims that could not be traced.

It never states that wallets have the same owner. Shared destinations and payout patterns describe the flow of funds only.

API: `POST /api/v1/intel/scam-network` with `{network, victims[], max_hops (1–3), max_addresses_per_victim, date_from, date_to, asset}`.
