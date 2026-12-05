# EVM Lending and Liquidation Event Intelligence

## Scope

The authenticated EVM transaction response decodes bounded receipt evidence for Aave V3-compatible event ABI shapes:

- `Supply(address,address,address,uint256,uint16)`
- `Withdraw(address,address,address,uint256)`
- `Borrow(address,address,address,uint256,uint8,uint256,uint16)`
- `Repay(address,address,address,uint256,bool)`
- `LiquidationCall(address,address,address,uint256,uint256,address,bool)`

Decoded fields include the pool/event-emitting contract, reserve or collateral/debt asset address, user, beneficiary, recipient, repayer, liquidator, raw amount, referral code, interest-rate mode, raw borrow rate and relevant boolean flags. For up to five unique reserve assets, AMLPro optionally calls ERC-20 `decimals()` at the transaction block and adds normalized amounts only when valid decimals are returned. Raw amounts are always preserved.

## ABI and source basis

The event declarations and indexed/non-indexed argument layout follow Aave's public IPool interface:
https://github.com/aave/aave-v3-core/blob/master/contracts/interfaces/IPool.sol

Aave's documentation describes Pool supply, withdraw, borrow, repay and liquidation operations:
https://aave.com/docs/aave-v3/smart-contracts/pool

## Interpretation limits

- A matching event topic and ABI shape do not authenticate the emitting contract as an official Aave deployment. Any contract can emit the same event signature.
- The UI labels these as **Aave V3-compatible**, not confirmed Aave.
- Raw amounts remain authoritative. Reserve token decimals are queried at the transaction block where archive RPC state is available; normalized amounts are shown only with valid decimals. If metadata is unavailable, only raw units are shown.
- Token symbols, prices, health factor, current debt and USD values are not inferred.
- The event is transaction receipt evidence, not a current debt, collateral, health-factor or account-state calculation.
- Borrow rate is preserved as a raw ray value; no APR/APY conversion is inferred.
- At most 500 receipt logs and 250 decoded events are processed. Malformed matching events are counted and skipped.
- Observed lending actors and event contracts/reserve addresses are included in transaction party screening. Actor pairs are included in transaction risk evidence.
- No transactions are signed or broadcast.

## API

Included in the authenticated endpoint:

`GET /api/v1/intel/tx/{network}/{tx_hash}`

Fields: `lending_events`, `lending_flow` and `lending_asset_metadata`.
