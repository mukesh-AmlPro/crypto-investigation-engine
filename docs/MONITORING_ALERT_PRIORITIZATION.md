# Monitoring alert groups and priority

AMLPro exposes authenticated alert groups at
`GET /api/v1/monitoring/alert-groups`. Groups are formed by the persisted
watchlist identifier and `alert_type` (the generating monitoring rule). Visibility
uses the same owner, assignee, Super Admin, and tenant scope as the existing alert
list. Results are capped at 500 groups per response and include `has_more`, `next_offset`,
and the total visible `group_count`; pass the returned offset to fetch the next bounded page.

## Priority method

Each group reports a deterministic priority score from 0 to 100 and its component
points:

- Highest observed alert severity: low 10, medium 20, high 30, critical 40.
- Evidence indicators: up to 12 points when a group contains a transaction-linked
  alert (excluding monitoring sentinel identifiers), plus 8 when the latest alert
  includes a non-empty provider source label.
- Exposure evidence: 10 points only when the latest alert includes a positive
  amount and an asset label. The amount is not priced or compared across assets.
- Freshness of the latest alert: 20 points within one hour, 15 within 24 hours,
  8 within seven days, otherwise zero; malformed or unavailable time gets zero.
- Recurrence: 2 points per alert after the first, capped at 10.

Bands are low below 35, medium from 35, high from 60, and critical from 80. The
score prioritises analyst attention; it is not the AMLPro risk score, an attribution,
or evidence that a person or wallet committed wrongdoing. Source labels and stored
transaction hashes are not independently verified by this prioritisation endpoint.
Cross-asset amount valuation is deliberately absent.

## Analyst override

An investigator may append a priority override through
`POST /api/v1/monitoring/alert-groups/{group_id}/priority-override` with
`{ "priority": "high", "rationale": "..." }`. A non-blank rationale is required.
The group identifier is a tenant-scoped SHA-256 digest of tenant, watch and rule
identity; it reveals no raw tenant ID. Overrides are appended to AMLPro's
hash-chained audit log with actor, time, priority and rationale; they never update
alerts or mutate a risk score.

The write is rejected with a generic 404 when the caller cannot see the complete
tenant-scoped group. Read responses omit override rationale when the caller's
current visibility covers only part of the group.

The API uses existing alert rows and the existing audit log, adds no database
migration, provider call, dependency, or paid service.
