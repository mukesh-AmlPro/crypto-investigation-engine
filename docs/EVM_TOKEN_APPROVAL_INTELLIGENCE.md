# EVM Token Approval Evidence

## Scope

The authenticated EVM transaction investigation response includes bounded receipt evidence for:

- `Approval(address,address,uint256)`
- `ApprovalForAll(address,address,bool)`

The decoder records contract, owner, operator/spender, event index, raw approved value or boolean, and whether the event represented a zero/revoked or non-zero/set value.

## Standard ambiguity

The `Approval(address,address,uint256)` signature is shared by ERC-20 and ERC-721. Its event signature alone does not distinguish an allowance from a token-specific approval. AMLPro therefore reports it as `ERC-20/ERC-721 (ambiguous)` and preserves the raw value without interpreting it as a token ID or allowance amount.

`ApprovalForAll(address,address,bool)` is shared by ERC-721 and ERC-1155. AMLPro reports it as `ERC-721/ERC-1155 (ambiguous)` unless separate contract-standard verification is added.

## Coverage and limits

- At most 500 receipt logs are inspected and at most 500 approval rows are returned.
- Malformed matching events are counted and skipped.
- These are historical receipt events, not current allowance or operator state. Later approval/revocation events may change state.
- A non-zero Approval value is not automatically classified as unlimited or dangerous; a zero value is represented as revoked in that event.
- The decoder does not query current allowance, token ownership, or approval state at a block.
- The transaction party set and sanctions risk calculation include observed approval owners and operators/spenders.
- No transaction is signed or broadcast.

## API

Approval evidence is included in the existing authenticated endpoint:

`GET /api/v1/intel/tx/{network}/{tx_hash}`

Fields: `token_approvals` and `approval_flow`.
