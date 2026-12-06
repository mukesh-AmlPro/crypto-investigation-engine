# Cross-chain bridge evidence and counter-evidence (#138)

`POST /api/v1/intel/crosschain` compares a source and a destination transaction. It answers with:
- `correlation_confidence`;
- the `checks` table;
- `evidence` (supporting);
- `counter_evidence` (hard or soft);
- `same_bridge`;
- a one-sentence `rationale`.

## Decision rules

| Outcome | Requires |
|---|---|
| Insufficient evidence | No documented bridge contract (`category = bridge`, approved label) on the source side. Amount and time similarity never link transactions. |
| Low | Any **hard** counter-evidence, or amount/timing not consistent. |
| Medium | Source bridge contract, fee-consistent amount (90–100 %, same asset), destination 0–24 h after the source, no hard counter-evidence. The destination is not matched to the same bridge. |
| High | All of Medium, **plus** a bridge label on the destination side with the **same bridge entity**, and **no counter-evidence at all**. A code-level guard caps anything else at Medium. |

**Hard counter-evidence:**
- the two sides are labelled as different bridge entities;
- the source bridge has no documented deployment on the destination network;
- the destination transaction precedes the source;
- more of the same asset was received than was sent;
- the source or destination transaction failed or reverted.

**Soft counter-evidence:**
- the delay exceeds 24 h;
- the destination received less than 90 % of the source amount;
- the assets differ with no swap evidence.

Soft items are reported but do not force Low on their own.

## Bridge identity

The bundled official pack (`label_packs/official_bridges.json`, version 2026-12-06) records an `entity` for each operator-published contract: OP Mainnet, Base, Arbitrum One, and Polygon PoS / FxPortal. When the pack loads, `entity` is backfilled on rows that were loaded earlier. Manual bridge labels keep whatever entity the analyst records. Without an entity, a link can reach at most Medium.

## Provenance

Every bridge evidence item carries:
- the labelled address;
- the label text;
- the classification;
- the documentation URL.

Canvas bridge links store the rationale, evidence and counter-evidence. The canvas PDF export prints the rationale and the counter-evidence for each link.

## Limits

- This is an analytical assessment. It is not proof of common control.
- Message-level decoders (for example Hyperlane message IDs, PRs #98 and #113) are not on `main` yet, and are not used here.
- Multi-hop expansion budgets and per-hop coverage (also in #138's scope) remain open.

## Tests

`backend/tests/test_crosschain_evidence.py` (29 tests) covers:
- the exhaustive no-High property over 16 combinations;
- every hard counter-evidence type;
- the one-sided cap;
- the entity-less cap;
- the end-to-end official pack;
- loader backfill;
- PDF export provenance.

A negative control that removes the same-bridge requirement fails 4 tests.
