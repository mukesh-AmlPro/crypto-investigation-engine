# Analyst Incident Intelligence Library

## Source and review model

The library is backed by the existing public scam-report intake and Super Admin review workflow. Only reports with status `accepted` are returned. `unverified` and `rejected` reports are excluded from search, wallet profiles and transaction investigations.

Accepting a report is an analyst review decision, not proof of every narrative detail. Analysts must inspect the linked blockchain evidence and evidence URLs before drawing conclusions. Reports without a transaction hash or source URL may still appear as reviewed address reports, but the UI identifies missing source links.

## Search

Authenticated endpoint:

`GET /api/v1/intel/incidents?network=ethereum&address=0x...`

Supported filters:

- `network`
- exact `address` (requires network and chain-specific address validation)
- exact `tx_hash` (requires network)
- `scam_type`
- bounded `limit` and `offset`

The endpoint returns only accepted reports and includes evidence URLs, review timestamp, linked address/transaction and source type.

## Privacy and interpretation

The incident search surface deliberately excludes reporter contact information, free-text narrative descriptions, claimed loss amounts, reviewer identity and private review notes. These fields remain in the restricted report-review workflow and are not copied into analyst search results.

An accepted community report is not an independently verified attribution. The library does not identify real-world persons, infer wallet ownership, or automatically treat an incident report as a sanctions match. Blockchain address and transaction evidence remains the only supported investigation scope.

## Integration

- Wallet profiles show accepted incident matches for the wallet and returned counterparties.
- Transaction investigations show accepted matches by transaction hash and involved addresses.
- Unverified/rejected submissions do not influence the incident panel.
- Existing label creation remains a separate, explicit Super Admin action during report review.
