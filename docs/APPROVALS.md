# Token approval investigation (master prompt §19) — methodology `approvals-0.1`

**Wallet intelligence → Token approvals → Check approvals** (EVM networks: Ethereum, BNB Smart Chain, Polygon, Arbitrum, Optimism, Avalanche C-Chain, Base, Sonic). API: `GET /api/v1/intel/approvals/{network}/{address}`.

## What is read
| Event | Meaning |
|---|---|
| ERC-20 `Approval(owner, spender, value)` | Token allowance. `unlimited` when value ≥ 2^255 |
| ERC-721 `Approval` (4 topics) | Single NFT approval |
| `ApprovalForAll(owner, operator, approved)` | Operator over a whole NFT collection |
| Permit2 `Approval` / `Permit` (only from `0x000000000022D473030F116dDEE9F6B43aC78BA3`) | Allowance via Uniswap Permit2, including signature permits; expiration shown |

- For each token and spender, the **latest event** gives the state: *active*, or *revoked* (amount 0, or approved=false).
- The **current ERC-20 allowance** is also read live with `allowance(owner, spender)` on the public RPC.
- Spender labels are shown with their classification.

## Linking approvals to transfers
AMLPro takes the wallet's outgoing token transfers in approved tokens (2 history pages) and looks up the real sender of up to 15 of them. A transfer is listed under **Transfers made by someone other than the wallet** when the transaction was sent by another address. It is linked to an earlier approval when the sender, or the contract called, is that approval's spender.

The chain shown is: victim → approval tx → spender → transfer tx → destination. **An approval alone never proves theft.**

## Data sources and coverage
1. Etherscan API V2 `getLogs` (full history), when `AMLPRO_ETHERSCAN_API_KEY` is set.
2. Routescan (Avalanche) or Blockscout `getLogs` (full history, no key).
3. Otherwise the public RPC `eth_getLogs` over the **last 50,000 blocks only**. This is shown as partial, with a note.

Explorer `getLogs` returns at most 1,000 events per event type; reaching that limit is reported.

AMLPro is read-only and cannot revoke approvals. TRON TRC-20 approvals are not supported yet.
