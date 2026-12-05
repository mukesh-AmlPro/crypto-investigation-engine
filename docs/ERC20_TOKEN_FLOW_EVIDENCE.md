# AMLPro Trace — ERC-20 Token Flow Evidence

## Transaction endpoint

The existing authenticated transaction investigation endpoint now enriches standard ERC-20 receipt-log movements with token-flow evidence:

- token contract address;
- sender and recipient decoded from indexed event topics;
- raw integer amount;
- normalized amount only when token decimals are known and valid;
- token symbol when provider metadata is available;
- event log index;
- explicit token standard and metadata-known flag.

A transaction-level `token_flow` summary reports decoded event count, unique token contracts, unknown-decimal count, malformed matching-log count, and whether the receipt-log safety limit was reached.

## Decoding rules

Only the canonical ERC-20 `Transfer(address,address,uint256)` event shape is included: exactly three topics, canonical 32-byte indexed address topics, and one 32-byte data word. ERC-721 uses a different indexed layout and is not silently interpreted as ERC-20. ERC-721 and ERC-1155 support are separate future work.

The implementation caps receipt logs inspected per transaction at 500. Token metadata is requested once per contract per transaction, not once per event. If metadata is unavailable, raw units are preserved and the UI labels decimals as unknown. It does not assume 18 decimals.

Malformed matching logs are skipped and counted rather than causing the entire transaction investigation to fail. Non-Transfer logs are outside this ERC-20 view.

## Interpretation and limitations

- A Transfer event is contract-emitted evidence; a malicious or non-standard contract can emit misleading events.
- A standard event does not independently prove token legitimacy, economic value, beneficial ownership, or that a token is redeemable.
- Rebasing, fee-on-transfer, reflection, bridge, wrapped-asset, and non-standard token mechanics may require contract-specific analysis.
- This feature does not classify scam tokens, verify token contracts, or establish legal ownership.
- Provider receipt completeness and historical availability remain provider-dependent.
- This view is ERC-20 only. NFT and ERC-1155 batch event decoding are not claimed.

The feature is read-only and does not sign, submit, or broadcast transactions.
