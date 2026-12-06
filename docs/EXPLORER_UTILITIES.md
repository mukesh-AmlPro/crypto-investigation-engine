# Explorer utilities (issue #141)

Page: **Investigate → Explorer utilities** (`#utilities`). API under `/api/v1/intel/utilities`, behind the
same authenticated, audited investigation guard as every other intelligence route.

| Utility | Endpoint | Data source |
|---|---|---|
| Call-data decoder | `POST /decode-calldata` `{calldata, abi?}` | Offline. Selectors computed with Keccak-256 from published interface signatures (ERC-20, ERC-721, ERC-1155, EIP-2612, WETH, Safe `execTransaction`, `multicall(bytes[])`), or from the ABI the investigator pastes. |
| Standard selector list | `GET /selectors` | Same table, for transparency. |
| Public explorer link | `GET /explorer-links/{network}/{address\|tx}/{value}` | Fixed public explorer hosts; the value must pass the network's own validation (addresses) or identifier shape (transactions). |

Honesty rules
- An unknown selector is reported as `unknown_selector`; the function is never guessed and no third-party selector database is used.
- Arguments that do not match the ABI encoding are reported as `malformed`; tuple parameters as `unsupported`.
- Risk notes describe what a call authorises (unlimited approvals, operator approvals, EIP-2612 permits, Safe DELEGATECALL). They never claim that funds were taken.
- Decoding shows what a call asks for; it does not prove that it executed.
- Monero has no address link: explorers cannot show Monero address activity by design.

Existing foundations reused rather than duplicated: approval investigation (`/intel/approvals`), CSV/XLSX/PDF
history export (`/intel/history`), provenance-aware labels (`/labels`), address network detection
(`/chains/detect/{address}`). A browser extension is not built: no need for host permissions was justified.
