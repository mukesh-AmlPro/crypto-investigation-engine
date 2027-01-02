# Explorer

Explain one wallet, transaction or contract from the chain's own records. Tracker section: S4 in [ROADMAP.md](../../ROADMAP.md).

## Fixed rules

- A failed call moves nothing; a delegatecall moves nothing.
- Unknown is shown as unknown, never as zero.
- A contract is read with the code it had at the block of the transaction.
- A simulation is labelled as one and is never evidence of what happened.

## Audit of 2 January 2027

60 benchmark points: 26 complete, 34 open. Open points by roadmap stage: stage 1: 10, stage 3: 22, stage 4: 1, stage 5: 1.

## Read more

- [EVM_EXECUTION_TRACING.md](../../docs/EVM_EXECUTION_TRACING.md)
- [EXPLORER_UTILITIES.md](../../docs/EXPLORER_UTILITIES.md)
