# ChainGate hosted RPC (optional)

AMLPro can use [ChainGate](https://chaingate.dev) as a JSON-RPC source for five EVM networks. ChainGate is **RPC-only** for these networks. It provides no indexed wallet history, so it does not replace Blockscout or Etherscan.

## Facts used (from ChainGate's official SDK)

Source: npm package `chaingate` 1.3.1 (MIT, homepage chaingate.dev): `dist/ChainGate/RpcUrls.js` and the README sections "RPC-only (hosted)" and "API Key".

| Item | Value |
|---|---|
| RPC endpoint | `https://api.chaingate.dev/rpc/{network}` |
| Authentication | `api_key` query parameter (`?api_key=<key>`) |
| Keyless use | allowed, but rate-limited per IP; AMLPro uses ChainGate only when a key is configured |
| Indexed address history | **not available** for these networks ("not part of the JSON-RPC spec") |

| AMLPro network | ChainGate slug | Endpoint |
|---|---|---|
| bnb-smart-chain | `bnb` | `https://api.chaingate.dev/rpc/bnb` |
| polygon | `polygon` | `https://api.chaingate.dev/rpc/polygon` |
| arbitrum-one | `arbitrum` | `https://api.chaingate.dev/rpc/arbitrum` |
| base | `base` | `https://api.chaingate.dev/rpc/base` |
| sonic | `sonic` | `https://api.chaingate.dev/rpc/sonic` |

## Configuration

| Variable | Required | Value |
|---|---|---|
| `AMLPRO_CHAINGATE_API_KEY` | yes, to enable | the raw key only. No quotes, no `?api_key=`, no URL. Allowed characters: `A-Z a-z 0-9 _ - . : = + /`, 8–300 long |
| `AMLPRO_CHAINGATE_TIMEOUT_SECONDS` | no | per-request timeout for ChainGate, 1–60 (default 10) |

You do **not** enter an endpoint URL. AMLPro builds `https://api.chaingate.dev/rpc/<slug>` itself and adds the key at request time. The key can also be set in Control centre → Data providers, where it is stored encrypted.

## Behaviour

- **RPC order:**
  1. an operator RPC URL (`<NETWORK>_RPC_URL`), if set;
  2. ChainGate, if the key is set;
  3. the default public node, unless an operator RPC URL replaced it.
- **Failover:** a timeout, transport error, HTTP 5xx/404, 401/403 (bad key) or 429 moves on to the next endpoint. Non-final endpoints get 2 attempts. A JSON-RPC `error` object is the node's answer, so it is not retried elsewhere.
- **Provenance:**
  - `status()` reports `rpc_provider`, `rpc_endpoints` and `rpc_fallbacks` (the reasons, redacted).
  - Balance and transaction results name the endpoint that actually answered.
  - History results carry `data_basis`: `indexed_explorer_api` (Blockscout/Etherscan) or `rpc_log_scan`. The latter is partial, has no native transfers, and is marked incomplete.
- **History is unchanged:** Blockscout and Etherscan remain the indexed history sources and are tried first. ChainGate is only used, as RPC, by the partial log-scan fallback. **These networks stay PARTIAL until an explorer key provides indexed history.** ChainGate alone never makes them LIVE.
- **Capabilities:** `GET /api/v1/networks` includes a `chaingate` block per network: `rpc: supported`, `indexed_history: not_offered`, and the key state (`configured`, `missing` or `invalid`). The key itself is never shown.
- **Secrets:**
  - the key is never stored in URLs, sources, provenance or error messages;
  - the httpx and httpcore loggers redact `api_key=`;
  - the tests fail if the key appears in any of these.

## Verification

- **Unit tests:** `backend/tests/test_chaingate.py` (32 tests, all HTTP mocked). Negative controls:
  - putting the key into the stored URL fails 8 tests;
  - removing failover fails 6.
- **Live:** the workflow `.github/workflows/chaingate-probe.yml` probes ChainGate **alone** (no fallback) for the five networks:
  - chain id;
  - block freshness;
  - balance;
  - receipt;
  - topic-only `eth_getLogs`.

  It uses the repository secret `AMLPRO_CHAINGATE_API_KEY` if present, otherwise the keyless tier.
