# Automatic Network Detection

## Endpoints

- `GET /api/v1/networks/catalog`: returns the 23-network roadmap catalog and distinguishes implemented adapters from planned networks.
- `GET /api/v1/networks/available`: returns adapters whose provider configuration is present. This is a configuration check, not a live connectivity probe.
- `POST /api/v1/networks/detect`: accepts JSON `{"address":"..."}` and returns possible networks based on address syntax.

## Detection behaviour

- EVM-style `0x` addresses return all eight EVM candidates (Ethereum, BNB Smart Chain, Polygon, Arbitrum, Optimism, Avalanche C-Chain, Base and Sonic). The address alone cannot identify which EVM chain was used.
- TRON Base58Check addresses are checksum-validated and return TRON.
- Bitcoin legacy Base58Check addresses are checksum-validated; Bitcoin Bech32 addresses are format-matched and still require provider-side validation.
- Litecoin and Bitcoin Cash formats are identified as roadmap candidates only.
- Solana Base58 public-key shape is identified as a roadmap candidate only.
- Unknown strings return no candidates; the detector does not guess.

## Important scope boundary

Detection is not the same as transaction investigation. Only Bitcoin, Ethereum and TRON adapters are implemented in this repository today. A provider must also be configured for provider-backed requests. The current Ethereum and TRON endpoints provide transaction lookup and balance, not full wallet transaction-history indexing. The detector therefore does not claim that a wallet's full history or a complete fund-flow graph is available merely because its address format was recognized.
