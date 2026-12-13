# Provider history coverage response contract (S2.16 partial)

The normalized history endpoint is:

`GET /api/v1/chains/{network}/address/{address}/history`

Each response continues to include `network`, `address`, `items`, `count`, `next_cursor`, and `complete_history`. It also includes the additive `coverage_confidence` object:

```json
{
  "schema_version": 1,
  "status": "PARTIAL",
  "provider_complete_history": false,
  "next_cursor_present": true,
  "next_cursor_state": "present",
  "evidence_basis": [
    "next_cursor_present",
    "provider_complete_history_false"
  ],
  "warnings": [],
  "note": "Page-level provider evidence only; this does not establish complete blockchain history."
}
```

Allowed `status` values:

- `PARTIAL`: a continuation cursor exists or the provider explicitly reports incomplete history.
- `PROVIDER_REPORTED_COMPLETE`: the provider says the page is complete and supplies no continuation cursor. This is not independent proof of all historical coverage.
- `UNVERIFIED`: the provider supplies neither a valid boolean completeness flag nor a cursor.
- `CONFLICTING_METADATA`: the provider says complete while also supplying a continuation cursor.

A cursor is valid only when it is a nonempty string. Empty, whitespace-only, or non-string cursor metadata is marked `malformed`, adds a warning, and cannot support a complete-page claim. The raw cursor is not copied into `coverage_confidence`.

The field is page-level evidence for the selected network and address. It is not a numeric confidence score, a provider-quality rating, a measure of address-history depth, or proof that AMLPro has complete chain data. Consumers must continue to show source and retrieval provenance from the existing response and distinguish source availability from coverage.

`backend/tests/test_provider_schema_contract.py` locks this schema across every registered adapter, including default-disabled networks. The fixture checks do not call external providers and do not establish live correctness. Live capability evidence remains available separately through the network health and capability verification workflows.
