"""ChainGate hosted JSON-RPC (https://chaingate.dev) as an optional RPC source for EVM networks.

Facts taken from ChainGate's official SDK (npm package ``chaingate`` 1.3.1, ``dist/ChainGate/RpcUrls.js``
and README "RPC-only (hosted)"):

* Endpoint: ``https://api.chaingate.dev/rpc/{network}`` with network slugs ``bnb``, ``polygon``,
  ``arbitrum``, ``base`` and ``sonic`` for the networks AMLPro uses here.
* Authentication: the API key travels as the ``api_key`` query parameter. A keyless tier exists but is
  rate-limited per IP, so AMLPro only uses ChainGate when ``AMLPRO_CHAINGATE_API_KEY`` is configured.
* Capability: for these five networks ChainGate is **RPC-only**. Its documentation states that address
  transaction history and token discovery are not available, because they are not part of JSON-RPC.
  ChainGate therefore never counts as an indexed history source in AMLPro.

The key is never written into stored URLs, provenance, source lists or error messages: it is passed to
httpx as a query parameter at request time, and the httpx/httpcore loggers redact it.
"""
from __future__ import annotations

import logging
import os
import re

ENV_KEY = "AMLPRO_CHAINGATE_API_KEY"
ENV_TIMEOUT = "AMLPRO_CHAINGATE_TIMEOUT_SECONDS"
BASE_URL = "https://api.chaingate.dev"
DOCS_URL = "https://docs.chaingate.dev"
TERMS_URL = "https://chaingate.dev"
DEFAULT_TIMEOUT = 10.0
SOURCE_NAME = "ChainGate RPC"

# AMLPro network id -> ChainGate RPC slug (official SDK RpcUrls). Only networks ChainGate documents.
SLUGS = {
    "bnb-smart-chain": "bnb",
    "polygon": "polygon",
    "arbitrum-one": "arbitrum",
    "base": "base",
    "sonic": "sonic",
}

KEY_RE = re.compile(r"^[A-Za-z0-9_\-.:=+/]{8,300}$")  # same character set the control centre accepts
_REDACT_RE = re.compile(r"(api_key=)[^&\s\"']+", re.IGNORECASE)


def redact(text: str) -> str:
    """Remove any api_key query value from text (log lines, error strings)."""
    return _REDACT_RE.sub(r"\1REDACTED", str(text))


def key_state() -> str:
    """'configured', 'missing' or 'invalid'. Never returns the key itself."""
    raw = os.getenv(ENV_KEY, "").strip()
    if not raw:
        return "missing"
    return "configured" if KEY_RE.fullmatch(raw) else "invalid"


def api_key() -> str:
    raw = os.getenv(ENV_KEY, "").strip()
    return raw if KEY_RE.fullmatch(raw or "") else ""


def timeout() -> float:
    try:
        value = float(os.getenv(ENV_TIMEOUT, str(DEFAULT_TIMEOUT)))
    except ValueError:
        return DEFAULT_TIMEOUT
    return value if 1 <= value <= 60 else DEFAULT_TIMEOUT


def rpc_url(network: str) -> str | None:
    """Keyless endpoint URL (safe to display), or None if ChainGate does not document this network."""
    slug = SLUGS.get(network)
    return f"{BASE_URL}/rpc/{slug}" if slug else None


def endpoint(network: str, key: str | None = None) -> dict | None:
    """RPC endpoint record for EVMChain, or None when ChainGate is not configured/supported."""
    key = api_key() if key is None else key
    url = rpc_url(network)
    if not url or not key:
        return None
    return {"name": SOURCE_NAME, "url": url, "params": {"api_key": key}, "timeout": timeout(), "kind": "chaingate"}


def capabilities(network: str) -> dict:
    """What ChainGate provides for a network, per its documentation (independent of AMLPro verification)."""
    supported = network in SLUGS
    return {
        "provider": "ChainGate",
        "network": network,
        "documented": supported,
        "rpc": "supported" if supported else "not_offered",
        "indexed_history": "not_offered",
        "basis": ("ChainGate lists this network as RPC-only (hosted JSON-RPC). Address transaction history and "
                  "token discovery are not available from ChainGate for it." if supported else
                  "ChainGate does not document a hosted RPC for this AMLPro network."),
        "endpoint": rpc_url(network),
        "auth": "api_key query parameter",
        "key_state": key_state(),
        "docs": DOCS_URL,
    }


def source_entry(network: str) -> dict:
    return {"name": SOURCE_NAME, "url": rpc_url(network), "type": "hosted JSON-RPC proxy", "terms": TERMS_URL,
            "notes": f"RPC only: balances, blocks, receipts, logs. ChainGate offers no indexed address history for "
                     f"this network. Enabled by {ENV_KEY}; the key is sent as the api_key query parameter and never shown."}


class _RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - malformed record, leave untouched
            return True
        if "api_key=" in message.lower():
            record.msg, record.args = redact(message), ()
        return True


_FILTER = _RedactFilter()


def install_log_redaction() -> None:
    for name in ("httpx", "httpcore"):
        log = logging.getLogger(name)
        if _FILTER not in log.filters:
            log.addFilter(_FILTER)


install_log_redaction()
