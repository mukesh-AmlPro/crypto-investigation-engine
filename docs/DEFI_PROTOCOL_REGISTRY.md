# DeFi protocol registry

The registry endpoint is available to authenticated investigators at
`GET /api/v1/intel/defi/protocol-registry`. It is read-only and makes no provider
or database calls. Pass `network` to filter the returned entries by a registered
network.

## Evidence model

Each record requires a chain-specific address, protocol and contract type,
deployment-source name, HTTPS source permalink pinned to a full commit SHA,
source license identifier, verification method, review date, confidence label,
confidence basis, and limitations.

The initial record is the Aave V3 Arbitrum Pool. Its address and `IPool` type
were checked against the `POOL` constant in the Aave DAO address-book source at
commit `d4e2ddba640c6d9d37ca91731bfc105c54db9656`. The upstream source declares
SPDX MIT. AMLPro stores the address and citation metadata, not copied source code.

`source_confirmed` means the pinned publisher source lists the record. It does
not mean the address is active, that the deployed bytecode was checked, or that
the source's publisher has verified ownership. No RPC query is performed.

## Review freshness and coverage

Records older than 180 days from their `last_reviewed` date are returned with
`review_state: stale` and their review age in days. The endpoint fails closed
with a generic 503 if committed registry data fails schema, source, date, network
or address validation.

Coverage is explicitly `CURATED_INITIAL_SUBSET`. The response reports the
current version and counts how many rows in the existing `official-defi-contracts`
source pack are not yet represented in this reviewed registry. An absent record
must not be interpreted as a protocol or address denial. The curated registry
must be expanded only after each record's source, type, review date, and evidence
strength have been checked.
