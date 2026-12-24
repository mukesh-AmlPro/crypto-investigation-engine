"""Data provider configuration for the Super Admin (master prompt sections 4, 30 and 31).

API keys and RPC/explorer URLs for the blockchain data sources can be set from the dashboard
instead of the server's env file:
* values are stored encrypted (Fernet, the same key as the evidence vault) and are never returned:
  the API shows only whether a value is set, where it comes from and a masked hint;
* a dashboard value overrides the server's env file; removing it restores the env-file value;
* changes apply immediately in this AMLPro process (adapters read their settings for every request)
  and are written to the audit trail without the value;
* only the keys listed here can be set.
"""
import os
import re
from datetime import datetime, timezone
import ipaddress
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit
from app.auth import require_recent_authentication, require_roles
from app.crypto_utils import decrypt_text, encrypt_text
from app.db import connect
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin/providers", tags=["Super Admin data providers"])

_EVM = {"ETHEREUM": "Ethereum", "BNB_SMART_CHAIN": "BNB Smart Chain", "POLYGON": "Polygon", "ARBITRUM_ONE": "Arbitrum One",
        "OPTIMISM": "Optimism", "AVALANCHE_C": "Avalanche C-Chain", "BASE": "Base", "SONIC": "Sonic"}
# key -> (kind, what it is for)
SETTINGS = {
    "AMLPRO_ETHERSCAN_API_KEY": ("secret", "Etherscan API V2 key: address history and approvals on EVM chains your plan covers (BNB Smart Chain, Sonic, …)"),
    "AMLPRO_BLOCKSCOUT_API_KEY": ("secret", "Blockscout PRO API key: full EVM address history (Polygon, Base, Arbitrum, Optimism, Ethereum)"),
    "AMLPRO_CHAINGATE_API_KEY": ("secret", "ChainGate key: hosted JSON-RPC for BNB Smart Chain, Polygon, Arbitrum, Base and Sonic "
                                           "(RPC only, no indexed history; public RPC stays as fallback)"),
    "AMLPRO_SUBSCAN_API_KEY": ("secret", "Subscan key: Polkadot history and transactions"),
    "AMLPRO_BLOCKCHAIR_KEY": ("secret", "Blockchair key: Bitcoin Cash (avoids HTTP 430 blocks)"),
    "AMLPRO_SOURCE_BITCOIN_CASH_BLOCKBOOK_URL": ("url", "Blockbook endpoint for Bitcoin Cash (alternative to Blockchair)"),
    "TRON_API_KEY": ("secret", "TronGrid key: higher TRON rate limits"),
    "AMLPRO_TRONSCAN_API_KEY": ("secret", "Tronscan key (free account): checks TRON traces of any age against a second source"),
    "AMLPRO_GOOGLE_SAFE_BROWSING_KEY": ("secret", "Google Safe Browsing API key (free, non-commercial use only): phishing and malware check in OSINT: domains"),
    "AMLPRO_ABUSECH_AUTH_KEY": ("secret", "abuse.ch Auth-Key (free, auth.abuse.ch): URLhaus and ThreatFox checks in OSINT: domains"),
    "SOLANA_RPC_URL": ("url", "Dedicated Solana RPC endpoint (the public one is heavily rate limited)"),
    "AMLPRO_TONCENTER_API_KEY": ("secret", "TON Center key: higher TON rate limits"),
    "AMLPRO_NEARBLOCKS_API_KEY": ("secret", "NearBlocks key: NEAR history rate limits"),
    "AMLPRO_KOIOS_TOKEN": ("secret", "Koios token: Cardano rate limits"),
    "AMLPRO_BLOCKCYPHER_TOKEN": ("secret", "BlockCypher token: Dogecoin rate limits"),
    "AMLPRO_SOURCE_NEAR_RPC_URL": ("url", "NEAR RPC endpoint"),
    "AMLPRO_SOURCE_POLKADOT_RPC_URL": ("url", "Polkadot RPC endpoint"),
    "AMLPRO_LLM_BASE_URL": ("url", "AI summaries (optional): OpenAI-compatible base URL, e.g. https://api.groq.com/openai/v1 "
                                   "or https://generativelanguage.googleapis.com/v1beta/openai"),
    "AMLPRO_LLM_MODEL": ("text", "AI summaries: model name, e.g. llama-3.3-70b-versatile (Groq) or gemini-2.5-flash (Gemini)"),
    "AMLPRO_LLM_API_KEY": ("secret", "AI summaries: API key for that provider (free tiers: Groq, Google AI Studio)"),
    **{f"{p}_RPC_URL": ("url", f"{name} JSON-RPC endpoint (balances, transactions, approval checks)") for p, name in _EVM.items()},
}
SECRET_RE = re.compile(r"^[A-Za-z0-9_\-.:=+/]{4,300}$")
TEXT_RE = re.compile(r"^[A-Za-z0-9_\-.:/@]{2,100}$")
_ENV_ORIGINAL: dict[str, str | None] = {}


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS provider_settings (
        key TEXT PRIMARY KEY, value_encrypted TEXT NOT NULL, updated_at TEXT NOT NULL, updated_by TEXT NOT NULL)""")


def _snapshot_env():
    if not _ENV_ORIGINAL:
        for k in SETTINGS:
            _ENV_ORIGINAL[k] = os.environ.get(k)


def apply_settings(db=None) -> int:
    """Load dashboard values into this process's environment (called at start-up and after changes)."""
    _snapshot_env()
    owns = db is None
    db = db or connect()
    try:
        ensure_schema(db)
        stored = {r[0]: r[1] for r in db.execute("SELECT key, value_encrypted FROM provider_settings")}
    finally:
        if owns:
            db.close()
    applied = 0
    for k in SETTINGS:
        if k in stored:
            try:
                os.environ[k] = decrypt_text(stored[k])
                applied += 1
                continue
            except Exception:
                pass  # undecryptable (key rotated away): fall back to the env file
        if _ENV_ORIGINAL.get(k) is not None:
            os.environ[k] = _ENV_ORIGINAL[k]
        else:
            os.environ.pop(k, None)
    from app.chains import base
    base.CACHE.items.clear()
    return applied


def _mask(kind: str, value: str | None) -> str | None:
    if not value:
        return None
    if kind == "url":
        u = urlparse(value)
        return f"{u.scheme}://{u.hostname}/…" if u.hostname else "set"
    if kind == "text":
        return value
    return "••••" + value[-4:] if len(value) > 8 else "••••"


@router.get("")
def list_providers(user=Depends(require_roles(SUPER_ADMIN))):
    _snapshot_env()
    with connect() as db:
        ensure_schema(db)
        stored = {r["key"]: dict(r) for r in db.execute("SELECT key, updated_at, updated_by FROM provider_settings")}
    items = []
    for k, (kind, text) in SETTINGS.items():
        current = os.environ.get(k)
        source = "dashboard" if k in stored else ("server env file" if _ENV_ORIGINAL.get(k) else "not set")
        items.append({"key": k, "kind": kind, "description": text, "source": source, "is_set": bool(current),
                      "hint": _mask(kind, current), "updated_at": stored.get(k, {}).get("updated_at"),
                      "updated_by": stored.get(k, {}).get("updated_by"), "env_value_present": bool(_ENV_ORIGINAL.get(k))})
    return {"items": items, "note": "Values are stored encrypted and never shown. After a change, run a live check in Network centre."}


class ProviderValue(BaseModel):
    model_config = {"extra": "forbid"}
    value: str = Field(min_length=4, max_length=500)


PRIVATE_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")


def private_url_host(host: str) -> bool:
    """True for loopback, private, link-local (cloud metadata), multicast, reserved or unspecified IP literals and for
    local-only host names. A dashboard-entered provider URL must not point the server at its own network; an operator
    who runs a self-hosted node on a private address opts in with AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS=1."""
    host = (host or "").strip().lower().rstrip(".")
    if host == "localhost" or host.endswith(PRIVATE_HOST_SUFFIXES) or "." not in host and ":" not in host:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
            or ip.is_unspecified or not ip.is_global)


def private_provider_urls_allowed() -> bool:
    return os.getenv("AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS", "").strip().lower() in ("1", "true", "yes")


@router.put("/{key}")
def set_provider(key: str, payload: ProviderValue, user=Depends(require_roles(SUPER_ADMIN)),
                 _step_up=Depends(require_recent_authentication)):
    if key not in SETTINGS:
        raise HTTPException(status_code=404, detail="Unknown provider setting")
    kind = SETTINGS[key][0]
    value = payload.value.strip().strip("<>\"'")
    if value.lower().startswith(("abc123", "paste", "your", "yahan", "xxx")):
        raise HTTPException(status_code=422, detail="This looks like a placeholder, not a real value")
    if kind == "url":
        u = urlparse(value)
        if u.scheme != "https" or not u.hostname:
            raise HTTPException(status_code=422, detail="Enter a full https:// URL")
        if u.username or u.password:
            raise HTTPException(status_code=422, detail="Put credentials in the API key setting, not in the URL")
        if private_url_host(u.hostname) and not private_provider_urls_allowed():
            raise HTTPException(status_code=422, detail=("Provider URLs must use a public host. Local, private and cloud "
                                                         "metadata addresses are refused; an operator can allow a "
                                                         "self-hosted node with AMLPRO_ALLOW_PRIVATE_PROVIDER_URLS=1."))
        value = value.rstrip("/")
    elif kind == "text":
        if not TEXT_RE.match(value):
            raise HTTPException(status_code=422, detail="Use letters, digits and - _ . : / @ only")
    elif not SECRET_RE.match(value):
        raise HTTPException(status_code=422, detail="The key contains characters that API keys do not use")
    with connect() as db:
        ensure_schema(db)
        db.execute("""INSERT INTO provider_settings (key, value_encrypted, updated_at, updated_by) VALUES (?,?,?,?)
                      ON CONFLICT(key) DO UPDATE SET value_encrypted=excluded.value_encrypted, updated_at=excluded.updated_at,
                      updated_by=excluded.updated_by""",
                   (key, encrypt_text(value), datetime.now(timezone.utc).isoformat(), user["email"]))
        audit.record(db, "provider.setting_set", actor=user, target_type="provider_setting", target_id=key,
                     details={"kind": kind, "hint": _mask(kind, value)})
        apply_settings(db)
    return {"status": "saved", "key": key, "hint": _mask(kind, value), "next": "Run a live check in Network centre to confirm it works."}


@router.delete("/{key}")
def remove_provider(key: str, user=Depends(require_roles(SUPER_ADMIN)), _step_up=Depends(require_recent_authentication)):
    if key not in SETTINGS:
        raise HTTPException(status_code=404, detail="Unknown provider setting")
    with connect() as db:
        ensure_schema(db)
        if db.execute("DELETE FROM provider_settings WHERE key=?", (key,)).rowcount == 0:
            raise HTTPException(status_code=404, detail="No dashboard value is set for this key")
        audit.record(db, "provider.setting_removed", actor=user, target_type="provider_setting", target_id=key)
        apply_settings(db)
    return {"status": "removed", "key": key,
            "now_using": "server env file value" if _ENV_ORIGINAL.get(key) else "built-in default (no key)"}
