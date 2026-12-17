# Frozen investigation graph snapshots

AMLPro can freeze a graph into case evidence with:

`POST /api/v1/cases/{case_id}/evidence/snapshots`

The authenticated investigator must be permitted to edit the case (owner, assignee, or Super Admin); reviewers cannot add snapshots. Closed cases must be reopened first.

Request JSON:

```json
{
  "schema_version": 1,
  "graph": {
    "nodes": [{"id": "address-or-node-id"}],
    "edges": [{"id": "edge-id", "tx_hash": "observed-transaction-hash"}]
  }
}
```

Both `nodes` and `edges` must be arrays. The encoded request and canonical JSON are bounded by `AMLPRO_EVIDENCE_MAX_BYTES` (25 MiB default). The graph is serialized with sorted keys, compact separators, UTF-8, and non-finite numbers rejected. The SHA-256 is over that canonical `{"schema_version":1,"graph":...}` document.

A successful response includes `snapshot_id` (the evidence file id), `evidence_id`, `sha256`, `size_bytes`, and a safe file metadata projection. The file can be downloaded and verified with the existing case evidence vault routes. The case evidence ledger records type `investigation_snapshot` and `sha256:<digest>`; a case event and audit entry record only metadata and digest, never the graph body.

Snapshot bytes use the existing encrypted evidence vault, retention deadline, case authorization, integrity verification, and legal-hold controls. This endpoint does not modify a saved investigation in place and does not assert that graph relationships prove common ownership or wrongdoing. The investigator must review the graph before freezing it.

The evidence ledger also records the snapshot source label, server retrieval time, snapshot capture time, digest integrity state, and limitations. Its `verification_status` describes vault hash integrity only; it does not validate the graph's provenance or assertions. See [CASE_EVIDENCE_PROVENANCE.md](CASE_EVIDENCE_PROVENANCE.md) for the complete metadata contract.
