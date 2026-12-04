# UTXO address clustering (heuristic)

AMLPro exposes a seed-centred, one-hop common-input heuristic for UTXO networks:

- Endpoint: `GET /api/v1/intel/clusters/{network}/{address}?limit=50`
- Supported adapter family: UTXO only (Bitcoin, Litecoin, Dogecoin, Bitcoin Cash and Cardano where provider history includes input addresses).
- Evidence: confirmed transactions whose provider-supplied input set contains the requested seed address.
- Each candidate includes the co-spend transaction hashes, timestamps, provider provenance, count, and a low-confidence `HEURISTIC` classification.
- The endpoint is authenticated through the existing investigation API perimeter.

## Critical interpretation limits

Co-spending is **not proof of common ownership or control**. CoinJoin, collaborative spends, custodial wallets, exchanges, batching services and other transaction-construction patterns can create false links. AMLPro does not infer a real-world entity, does not create transitive clusters, and does not automatically change risk scores or sanctions outcomes.

Only confirmed transactions are considered. Results are limited to the fetched history page, and adapter input lists are capped at 25 addresses. The response preserves the history cursor, completeness flag, source and coverage note. A missing input list is not treated as evidence of no relationship.

This is an analyst lead only. Review the cited transaction on its source explorer and record an independent conclusion before using it in a case.
