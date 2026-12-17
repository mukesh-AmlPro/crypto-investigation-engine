"""Network health checks and live verification.

Status labels follow the master plan: a network is only LIVE after a real
check against its source succeeded; nothing is assumed from configuration.

    python -m app.chains.health          # verify every network against live sources
    python -m app.chains.health bitcoin  # one network
"""
import asyncio
import logging
import os
import re
import json
import sys
import time
from datetime import datetime, timezone

from app.chains.base import ChainError, NotConfigured, NotSupported, now_iso
from app.chains.registry import ORDER, get_adapter
from app.db import connect

# Sample addresses used only to exercise each source (activity not required).
SAMPLES = {
    "bitcoin": "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",
    "ethereum": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "bnb-smart-chain": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "polygon": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "arbitrum-one": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "optimism": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "avalanche-c": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "base": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "sonic": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "tron": "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t",
    "solana": "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",
    "xrp-ledger": "rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh",
    "near": "wrap.near",
    "bitcoin-cash": "bitcoincash:qpm2qsznhks23z7629mms6s4cwef74vcwvy22gdx6a",
}


log = logging.getLogger("amlpro.health")


def ensure_health_schema(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS network_health (
        network TEXT PRIMARY KEY, status TEXT NOT NULL, latest_block TEXT, checked_at TEXT NOT NULL,
        latency_ms INTEGER, checks_json TEXT NOT NULL DEFAULT '{}', error TEXT)""")
    columns = {row["name"] for row in db.execute("PRAGMA table_info(network_health)")}
    if "last_success_at" not in columns:
        db.execute("ALTER TABLE network_health ADD COLUMN last_success_at TEXT")
    if "details_redacted" not in columns:
        db.execute("ALTER TABLE network_health ADD COLUMN details_redacted INTEGER NOT NULL DEFAULT 0")
    db.execute("""UPDATE network_health SET last_success_at=checked_at
                  WHERE status='LIVE' AND last_success_at IS NULL""")
    # One-time cleanup for rows written by older versions, which stored raw
    # provider exception strings in checks_json/error.
    for row in db.execute(
        """SELECT network, status, checks_json FROM network_health
           WHERE details_redacted=0"""
    ).fetchall():
        try:
            old_checks = json.loads(row["checks_json"] or "{}")
        except (TypeError, ValueError):
            old_checks = {}
        safe_checks = {str(k): _safe_check_state(v) for k, v in old_checks.items()}
        status = {"UNAVAILABLE": "OFFLINE", "RATE_LIMITED": "DEGRADED"}.get(row["status"], row["status"])
        error_code = _error_code({"status": status, "checks": old_checks})
        db.execute(
            """UPDATE network_health SET checks_json=?, error=?, details_redacted=1
               WHERE network=?""",
            (json.dumps(safe_checks), error_code, row["network"]),
        )
    db.execute("""CREATE TABLE IF NOT EXISTS source_health (
        network TEXT NOT NULL, capability TEXT NOT NULL, source_id TEXT NOT NULL,
        source_name TEXT, attribution TEXT NOT NULL, status TEXT NOT NULL,
        checked_at TEXT NOT NULL, last_success_at TEXT, latency_ms INTEGER, error_code TEXT,
        PRIMARY KEY(network, capability, source_id)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS source_health_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT, network TEXT NOT NULL, capability TEXT NOT NULL,
        source_id TEXT NOT NULL, source_name TEXT, attribution TEXT NOT NULL, status TEXT NOT NULL,
        checked_at TEXT NOT NULL, latency_ms INTEGER, error_code TEXT
    )""")
    db.execute("""CREATE INDEX IF NOT EXISTS idx_source_health_history_latest
                  ON source_health_history(network, capability, source_id, id DESC)""")
    db.execute("""CREATE TABLE IF NOT EXISTS network_health_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        network TEXT NOT NULL,
        status TEXT NOT NULL,
        checked_at TEXT NOT NULL,
        latest_block TEXT,
        latency_ms INTEGER,
        error_code TEXT,
        checks_json TEXT NOT NULL DEFAULT '{}'
    )""")
    db.execute("""CREATE INDEX IF NOT EXISTS idx_network_health_history_latest
                  ON network_health_history(network, id DESC)""")
    db.execute("""CREATE TABLE IF NOT EXISTS network_health_job_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL,
        status TEXT NOT NULL,
        started_at TEXT NOT NULL,
        finished_at TEXT NOT NULL,
        duration_ms INTEGER NOT NULL,
        network_count INTEGER NOT NULL,
        live_count INTEGER NOT NULL DEFAULT 0,
        partial_count INTEGER NOT NULL DEFAULT 0,
        degraded_count INTEGER NOT NULL DEFAULT 0,
        offline_count INTEGER NOT NULL DEFAULT 0,
        other_count INTEGER NOT NULL DEFAULT 0,
        error_code TEXT
    )""")
    db.execute("""CREATE INDEX IF NOT EXISTS idx_network_health_jobs_latest
                  ON network_health_job_history(id DESC)""")


def _age_seconds(timestamp: str | None, now: datetime | None = None) -> int | None:
    """Age of a recorded health observation, not blockchain-head lag."""
    if not isinstance(timestamp, str) or not timestamp:
        return None
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        moment = now or datetime.now(timezone.utc)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return max(0, int((moment - parsed).total_seconds()))
    except (OverflowError, TypeError, ValueError):
        return None


def _safe_check_state(value) -> str:
    """Reduce provider errors to a bounded status label before exposing health."""
    if value == "ok":
        return "ok"
    text = str(value or "").lower()
    if "rate limit" in text or "rate_limited" in text:
        return "rate_limited"
    if text.startswith("needs key"):
        return "needs key: provider key required"
    if text.startswith("partial"):
        return "partial: limited coverage"
    if text.startswith("not supported"):
        return "not supported"
    if text.startswith("failed"):
        return "failed: provider request failed"
    return "recorded"


def _error_code(result: dict) -> str | None:
    values = [str(v).lower() for v in (result.get("checks") or {}).values()]
    if any("rate limit" in value or "rate_limited" in value for value in values):
        return "rate_limited"
    if any(value.startswith("failed") for value in values):
        return "provider_error"
    if any(value.startswith("needs key") for value in values):
        return "provider_key_required"
    if result.get("status") == "OFFLINE":
        return "source_unreachable"
    if result.get("status") != "LIVE":
        return "partial_capability"
    return None


def _sample(network: str) -> str | None:
    """Known public address, or a checksum-valid generated one (activity not expected)."""
    if SAMPLES.get(network):
        return SAMPLES[network]
    from app.chains.evm_config import EVM_CONFIG
    if network in EVM_CONFIG:
        return SAMPLES["ethereum"]
    if network == "monero":
        return None
    from app.chains.vectors import VALID
    return (VALID.get(network) or [None])[0]


def _source_identity(adapter, result: dict, capability: str) -> tuple[str, str | None]:
    """Return a declared static source name/id only when this response identifies its actual origin.

    Never infer an upstream from adapter defaults or process-global fallback state. Configured
    RPC endpoints and mixed-source balances are deliberately unknown.
    """
    if capability == "balance" and getattr(adapter, "family", "") == "EVM":
        return "unknown", None
    if result.get("token_balances_source") or result.get("tokens"):
        return "unknown", None

    observed_names = []
    rpc_name = result.get("rpc_provider")
    if isinstance(rpc_name, str) and rpc_name:
        observed_names.append(rpc_name)
    source_name = result.get("source")
    if isinstance(source_name, str) and source_name:
        observed_names.append(source_name)
    if capability == "history":
        item_names = {item.get("source") for item in result.get("items", [])
                      if isinstance(item, dict) and isinstance(item.get("source"), str) and item.get("source")}
        if len(item_names) == 1:
            observed_names.extend(item_names)
        elif len(item_names) > 1:
            return "unknown", None

    source_url = result.get("source_url")
    if not isinstance(source_url, str):
        return "unknown", None
    try:
        from urllib.parse import urlsplit
        actual = urlsplit(source_url)
        if actual.scheme.lower() != "https" or not actual.hostname or actual.username or actual.password:
            return "unknown", None
        actual_origin = (actual.scheme.lower(), actual.hostname.lower(), actual.port or 443)
    except (TypeError, ValueError):
        return "unknown", None

    for entry in getattr(adapter, "sources", []) or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not isinstance(entry.get("url"), str):
            continue
        if "configured" in str(entry.get("type", "")).lower():
            continue
        if entry["name"] not in observed_names:
            continue
        try:
            declared = urlsplit(entry["url"])
            if declared.scheme.lower() != "https" or not declared.hostname or declared.username or declared.password:
                continue
            declared_origin = (declared.scheme.lower(), declared.hostname.lower(), declared.port or 443)
        except (TypeError, ValueError):
            continue
        if declared_origin != actual_origin:
            continue
        # IDs are derived only from repository-declared source names, never endpoint URLs.
        import re
        slug = re.sub(r"[^a-z0-9]+", "-", entry["name"].lower()).strip("-")[:48] or "source"
        return slug, entry["name"]
    return "unknown", None


def _source_error_code(exc: Exception | None) -> str | None:
    if exc is None:
        return None
    code = getattr(exc, "code", None)
    return code if isinstance(code, str) and code.replace("_", "").isalnum() else "provider_error"


async def check(network: str, deep: bool = True) -> dict:
    adapter = get_adapter(network)
    started = time.monotonic()
    checks, latest, error = {}, None, None
    source_observations = []
    try:
        st = await adapter.status()
        latest = st.get("latest_block")
        checks["status"] = "ok"
    except ChainError as exc:
        checks["status"] = f"failed: {exc}"
        error = str(exc)
    except Exception as exc:  # network stack errors
        checks["status"] = f"failed: {type(exc).__name__}"
        error = type(exc).__name__
    if deep and network == "monero":
        checks.update(balance="not supported", history="not supported")
    sample = _sample(network)
    if deep and checks["status"] == "ok" and sample:
        for capability in ("balance", "history"):
            capability_started = time.monotonic()
            capability_result, capability_error, observation_status = None, None, "ok"
            try:
                if capability == "history":
                    capability_result = await adapter.history(sample, 5)  # small page: verification, not bulk download
                    if capability_result.get("partial_source"):
                        checks[capability] = "partial: " + (capability_result.get("coverage_note") or "fallback source")
                        observation_status = "partial"
                    else:
                        checks[capability] = "ok"
                else:
                    capability_result = await adapter.balance(sample)
                    checks[capability] = "ok"
            except NotConfigured as exc:
                capability_error, observation_status = exc, "needs_key"
                checks[capability] = f"needs key: {exc}"
            except NotSupported as exc:
                capability_error, observation_status = exc, "not_supported"
                checks[capability] = "not supported"
            except ChainError as exc:
                capability_error, observation_status = exc, "failed"
                checks[capability] = f"failed: {exc}"
            except Exception as exc:
                capability_error, observation_status = exc, "failed"
                checks[capability] = f"failed: {type(exc).__name__}"
            source_id, safe_source_name = _source_identity(adapter, capability_result or {}, capability)
            source_observations.append({
                "capability": capability, "source_id": source_id, "source_name": safe_source_name,
                "attribution": "identified" if safe_source_name else "unknown",
                "status": observation_status, "checked_at": now_iso(),
                "latency_ms": int((time.monotonic() - capability_started) * 1000),
                "error_code": _source_error_code(capability_error),
            })
    # Rate limits are temporary capability degradation, not proof that a
    # network is offline. Apply this before the status-endpoint failure check
    # because that endpoint itself can be rate-limited.
    rate_limited = any("rate limit" in str(v).lower() for v in checks.values())
    if rate_limited:
        status = "DEGRADED"
    elif checks["status"] != "ok":
        status = "OFFLINE"
    elif network == "monero":
        status = "PARTIAL"
    elif any(str(v).startswith("failed") for v in checks.values()):
        status = "DEGRADED"
    elif any(str(v).startswith(("needs key", "partial", "not supported")) for v in checks.values()):
        status = "PARTIAL"
    else:
        status = "LIVE"
    return {"network": network, "status": status, "latest_block": latest, "checked_at": now_iso(),
            "latency_ms": int((time.monotonic() - started) * 1000), "checks": checks, "error": error,
            "source_observations": source_observations}


def store(results: list[dict]) -> None:
    with connect() as db:
        ensure_health_schema(db)
        for r in results:
            checks = r.get("checks") or {}
            safe_checks = {str(k): _safe_check_state(v) for k, v in checks.items()}
            error_code = _error_code(r)
            latest_block = str(r["latest_block"]) if r.get("latest_block") is not None else None
            checked_at = r["checked_at"]
            previous = db.execute(
                "SELECT last_success_at FROM network_health WHERE network=?", (r["network"],)
            ).fetchone()
            last_success_at = checked_at if r.get("status") == "LIVE" else (previous["last_success_at"] if previous else None)
            db.execute("""INSERT INTO network_health
                          (network,status,latest_block,checked_at,latency_ms,checks_json,error,last_success_at,details_redacted)
                          VALUES (?,?,?,?,?,?,?,?,1) ON CONFLICT(network) DO UPDATE SET status=excluded.status,
                          latest_block=excluded.latest_block, checked_at=excluded.checked_at, latency_ms=excluded.latency_ms,
                          checks_json=excluded.checks_json, error=excluded.error,
                          last_success_at=excluded.last_success_at, details_redacted=1""",
                       (r["network"], r["status"], latest_block, checked_at, r.get("latency_ms"),
                        json.dumps(safe_checks), error_code, last_success_at))
            db.execute("""INSERT INTO network_health_history
                          (network,status,checked_at,latest_block,latency_ms,error_code,checks_json)
                          VALUES (?,?,?,?,?,?,?)""",
                       (r["network"], r["status"], checked_at, latest_block, r.get("latency_ms"),
                        error_code, json.dumps(safe_checks)))
            for observation in r.get("source_observations") or []:
                capability = observation.get("capability")
                source_id = observation.get("source_id") or "unknown"
                if capability not in ("balance", "history") or source_id != "unknown" and not re.fullmatch(r"[a-z0-9-]{1,48}", source_id):
                    continue
                source_name = observation.get("source_name") if source_id != "unknown" else None
                if not isinstance(source_name, str) or len(source_name) > 80:
                    source_name = None
                    source_id = "unknown"
                attribution = "identified" if source_name else "unknown"
                checked_at = observation.get("checked_at") or r["checked_at"]
                status = observation.get("status") if observation.get("status") in ("ok", "partial", "failed", "needs_key", "not_supported") else "failed"
                latency_ms = observation.get("latency_ms")
                if type(latency_ms) is not int or latency_ms < 0:
                    latency_ms = None
                error_code = observation.get("error_code")
                if not isinstance(error_code, str) or not re.fullmatch(r"[a-z0-9_]{1,40}", error_code):
                    error_code = None
                previous_source = db.execute(
                    "SELECT last_success_at FROM source_health WHERE network=? AND capability=? AND source_id=?",
                    (r["network"], capability, source_id),
                ).fetchone()
                last_success_at = checked_at if status in ("ok", "partial") else (
                    previous_source["last_success_at"] if previous_source else None
                )
                db.execute("""INSERT INTO source_health
                              (network,capability,source_id,source_name,attribution,status,checked_at,last_success_at,latency_ms,error_code)
                              VALUES (?,?,?,?,?,?,?,?,?,?)
                              ON CONFLICT(network,capability,source_id) DO UPDATE SET
                              source_name=excluded.source_name, attribution=excluded.attribution, status=excluded.status,
                              checked_at=excluded.checked_at, last_success_at=excluded.last_success_at,
                              latency_ms=excluded.latency_ms, error_code=excluded.error_code""",
                           (r["network"], capability, source_id, source_name, attribution, status, checked_at,
                            last_success_at, latency_ms, error_code))
                db.execute("""INSERT INTO source_health_history
                              (network,capability,source_id,source_name,attribution,status,checked_at,latency_ms,error_code)
                              VALUES (?,?,?,?,?,?,?,?,?)""",
                           (r["network"], capability, source_id, source_name, attribution, status, checked_at,
                            latency_ms, error_code))
                db.execute("""DELETE FROM source_health_history WHERE network=? AND capability=? AND source_id=?
                              AND id NOT IN (SELECT id FROM source_health_history
                                             WHERE network=? AND capability=? AND source_id=? ORDER BY id DESC LIMIT 100)""",
                           (r["network"], capability, source_id, r["network"], capability, source_id))
            # Keep a bounded recent history per network; the latest state remains
            # in network_health even when older history rows are pruned.
            db.execute("""DELETE FROM network_health_history
                          WHERE network=? AND id NOT IN
                            (SELECT id FROM network_health_history WHERE network=? ORDER BY id DESC LIMIT 100)""",
                       (r["network"], r["network"]))


def load() -> dict:
    with connect() as db:
        ensure_health_schema(db)
        rows = db.execute("SELECT * FROM network_health").fetchall()
        successful = {}
        for record in rows:
            successful[record["network"]] = record["last_success_at"]
    # Normalize legacy status labels and expose coarse error/check categories only.
    # Old installations may not yet have a history row for their latest LIVE check.
    legacy = {"UNAVAILABLE": "OFFLINE", "RATE_LIMITED": "DEGRADED"}
    items = {}
    for row in rows:
        item = dict(row)
        item["status"] = legacy.get(item["status"], item["status"])
        raw_checks = json.loads(item.pop("checks_json", "{}") or "{}")
        item["checks"] = {str(k): _safe_check_state(v) for k, v in raw_checks.items()}
        item["error"] = _error_code({"status": item["status"], "checks": raw_checks})
        item.pop("details_redacted", None)
        item["last_success_at"] = successful.get(item["network"])
        if item["last_success_at"] is None and item["status"] == "LIVE":
            item["last_success_at"] = item["checked_at"]
        items[item["network"]] = item
    observed_at = datetime.now(timezone.utc)
    for item in items.values():
        item["check_age_seconds"] = _age_seconds(item.get("checked_at"), observed_at)
        item["last_success_age_seconds"] = _age_seconds(item.get("last_success_at"), observed_at)
    return items


def load_history(network: str | None = None, limit: int = 20) -> dict:
    """Return bounded, provider-detail-free health history grouped by network."""
    limit = max(1, min(int(limit), 50))
    with connect() as db:
        ensure_health_schema(db)
        networks = [network] if network else [
            row["network"] for row in db.execute(
                "SELECT DISTINCT network FROM network_health_history ORDER BY network"
            ).fetchall()
        ]
        result = {}
        for name in networks:
            rows = db.execute("""SELECT id, network, status, checked_at, latest_block, latency_ms,
                                        error_code, checks_json FROM network_health_history
                                 WHERE network=? ORDER BY id DESC LIMIT ?""", (name, limit)).fetchall()
            if not rows:
                continue
            current = db.execute(
                "SELECT last_success_at, checked_at FROM network_health WHERE network=?", (name,)
            ).fetchone()
            last_success_at = current["last_success_at"] if current else None
            observed_at = datetime.now(timezone.utc)
            events = []
            for row in rows:
                checks = json.loads(row["checks_json"] or "{}")
                events.append({
                    "network": row["network"],
                    "status": row["status"],
                    "checked_at": row["checked_at"],
                    "latest_block": row["latest_block"],
                    "latency_ms": row["latency_ms"],
                    "error_code": row["error_code"],
                    "checks": checks,
                })
            sources = {}
            current_sources = db.execute(
                "SELECT * FROM source_health WHERE network=? ORDER BY capability, source_id", (name,)
            ).fetchall()
            for source in current_sources:
                source_events = db.execute("""SELECT source_id, source_name, attribution, status, checked_at,
                                                     latency_ms, error_code FROM source_health_history
                                              WHERE network=? AND capability=? AND source_id=?
                                              ORDER BY id DESC LIMIT ?""",
                                           (name, source["capability"], source["source_id"], limit)).fetchall()
                sources.setdefault(source["capability"], []).append({
                    "source_id": source["source_id"], "source_name": source["source_name"],
                    "attribution": source["attribution"], "status": source["status"],
                    "checked_at": source["checked_at"], "last_success_at": source["last_success_at"],
                    "check_age_seconds": _age_seconds(source["checked_at"], observed_at),
                    "last_success_age_seconds": _age_seconds(source["last_success_at"], observed_at),
                    "latency_ms": source["latency_ms"], "error_code": source["error_code"],
                    "events": [dict(event) for event in source_events],
                })
            result[name] = {
                "last_success_at": last_success_at,
                "last_success_age_seconds": _age_seconds(last_success_at, observed_at),
                "checked_at": current["checked_at"] if current else None,
                "check_age_seconds": _age_seconds(current["checked_at"], observed_at) if current else None,
                "events": events, "sources": sources,
            }
    return result


def record_job_run(*, kind: str, status: str, started_at: str, finished_at: str, duration_ms: int,
                   results: list[dict] | None = None, target_count: int = 0, error_code: str | None = None) -> None:
    """Persist a bounded summary of one background or admin-triggered health check."""
    kinds = {"scheduled_full", "scheduled_offline_recheck", "admin_manual"}
    statuses = {"completed", "failed", "cancelled"}
    safe_error_codes = {"provider_error", "internal_error"}
    if kind not in kinds or status not in statuses:
        raise ValueError("Invalid health job kind or status")
    if type(duration_ms) is not int or duration_ms < 0:
        raise ValueError("Invalid health job duration")
    if type(target_count) is not int or target_count < 0:
        raise ValueError("Invalid health job target count")
    if error_code not in safe_error_codes:
        error_code = None
    counts = {"LIVE": 0, "PARTIAL": 0, "DEGRADED": 0, "OFFLINE": 0}
    for result in results or []:
        result_status = result.get("status")
        if result_status in counts:
            counts[result_status] += 1
    network_count = len(results) if results is not None else target_count
    other_count = max(0, network_count - sum(counts.values()))
    with connect() as db:
        ensure_health_schema(db)
        db.execute("""INSERT INTO network_health_job_history
                      (kind,status,started_at,finished_at,duration_ms,network_count,live_count,partial_count,
                       degraded_count,offline_count,other_count,error_code)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (kind, status, started_at, finished_at, duration_ms, network_count,
                    counts["LIVE"], counts["PARTIAL"], counts["DEGRADED"], counts["OFFLINE"],
                    other_count, error_code))
        db.execute("""DELETE FROM network_health_job_history
                      WHERE id NOT IN (SELECT id FROM network_health_job_history ORDER BY id DESC LIMIT 100)""")


def load_job_history(limit: int = 20) -> list[dict]:
    """Return a bounded newest-first job summary with only fixed, coarse fields."""
    limit = max(1, min(int(limit), 50))
    with connect() as db:
        ensure_health_schema(db)
        rows = db.execute("""SELECT kind,status,started_at,finished_at,duration_ms,network_count,
                                    live_count,partial_count,degraded_count,offline_count,other_count,error_code
                             FROM network_health_job_history ORDER BY id DESC LIMIT ?""", (limit,)).fetchall()
    return [dict(row) for row in rows]


async def run_check_job(kind: str, networks: list[str] | None = None, *, retry_offline: bool = False,
                        retry_delay: float = 30) -> list[dict]:
    """Run and record one health-check job, preserving exceptions for manual callers."""
    started_at = now_iso()
    started = time.monotonic()
    target_count = len(networks) if networks is not None else len(ORDER)
    try:
        results = await check_all(networks=networks, retry_offline=retry_offline, retry_delay=retry_delay)
    except asyncio.CancelledError:
        record_job_run(kind=kind, status="cancelled", started_at=started_at, finished_at=now_iso(),
                       duration_ms=max(0, int((time.monotonic() - started) * 1000)), target_count=target_count)
        raise
    except Exception as exc:
        record_job_run(kind=kind, status="failed", started_at=started_at, finished_at=now_iso(),
                       duration_ms=max(0, int((time.monotonic() - started) * 1000)), target_count=target_count,
                       error_code="provider_error" if isinstance(exc, ChainError) else "internal_error")
        raise
    record_job_run(kind=kind, status="completed", started_at=started_at, finished_at=now_iso(),
                   duration_ms=max(0, int((time.monotonic() - started) * 1000)), results=results)
    return results


async def check_all(networks: list[str] | None = None, deep: bool = True, retry_offline: bool = False,
                    retry_delay: float = 30) -> list[dict]:
    targets = networks or ORDER
    semaphore = asyncio.Semaphore(6)

    async def guarded(n):
        async with semaphore:
            return await check(n, deep)

    results = await asyncio.gather(*(guarded(n) for n in targets))
    if retry_offline:
        # A single failed request (a blip at the source, a restart) should not leave a network OFFLINE until the next
        # scheduled run: check those once more after a pause and keep the second result.
        offline = [i for i, r in enumerate(results) if r["status"] == "OFFLINE"]
        if offline:
            await asyncio.sleep(retry_delay)
            again = await asyncio.gather(*(guarded(results[i]["network"]) for i in offline))
            for i, r in zip(offline, again):
                r.setdefault("checks", {})["retried"] = "rechecked after an OFFLINE result"
                results[i] = r
    store(results)
    return results


def interval_hours() -> float:
    try:
        return float(os.getenv("AMLPRO_HEALTH_INTERVAL_HOURS", "6"))
    except ValueError:
        return 6.0


def _latest_check_age_hours() -> float | None:
    from datetime import datetime, timezone
    times = [v.get("checked_at") for v in load().values() if v.get("checked_at")]
    if not times:
        return None
    try:
        newest = max(datetime.fromisoformat(t.replace("Z", "+00:00")) for t in times)
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - newest).total_seconds() / 3600


OFFLINE_RECHECK_HOURS = 0.5


def _offline_due(min_age_hours: float = OFFLINE_RECHECK_HOURS) -> list[str]:
    """Networks never checked (for example newly enabled), plus those whose last stored result is OFFLINE and at
    least min_age_hours old."""
    from datetime import datetime, timezone
    now, rows = datetime.now(timezone.utc), load()
    due = [n for n in ORDER if n not in rows]
    for network, row in rows.items():
        if row.get("status") != "OFFLINE" or network not in ORDER:
            continue
        try:
            age = (now - datetime.fromisoformat(str(row.get("checked_at")).replace("Z", "+00:00"))).total_seconds() / 3600
        except ValueError:
            age = min_age_hours
        if age >= min_age_hours:
            due.append(network)
    return due


async def background_loop(first_delay: float = 90) -> None:
    """Re-checks every network's public data source on a schedule, so the public status page shows a real,
    recent result instead of "not checked". Networks left OFFLINE are rechecked every 30 minutes in between.
    Read-only requests; failures are recorded, never retried in a burst."""
    hours = interval_hours()
    if hours <= 0:
        return
    await asyncio.sleep(first_delay)
    tick = min(hours, OFFLINE_RECHECK_HOURS) * 3600
    while True:
        age = _latest_check_age_hours()
        try:
            if age is None or age >= hours:
                await run_check_job("scheduled_full", retry_offline=True)
            elif (due := _offline_due()):
                await run_check_job("scheduled_offline_recheck", due)
        except Exception as exc:  # keep the loop alive; the next run tries again
            log.warning("scheduled network check failed: %s", type(exc).__name__)
        await asyncio.sleep(tick)


def main(argv: list[str]) -> int:
    results = asyncio.run(check_all(argv[1:] or None))
    width = max(len(r["network"]) for r in results)
    print(f"{'NETWORK'.ljust(width)}  STATUS       LATEST BLOCK   DETAILS")
    for r in results:
        details = ", ".join(f"{k}={v}" for k, v in r["checks"].items())
        print(f"{r['network'].ljust(width)}  {r['status'].ljust(11)}  {str(r['latest_block'] or '-').ljust(13)}  {details[:160]}")
    problems = [r for r in results if r["status"] != "LIVE" and r["network"] != "monero"]
    if problems:
        print("\nFULL DETAILS FOR NETWORKS THAT ARE NOT LIVE")
        for r in problems:
            print(f"- {r['network']} ({r['status']}):")
            for k, v in r["checks"].items():
                if v != "ok":
                    print(f"    {k}: {v}")
            if r.get("error"):
                print(f"    error: {r['error']}")
    live = sum(r["status"] == "LIVE" for r in results)
    degraded = [r["network"] for r in results if r["status"] == "DEGRADED"]
    print(f"\n{live}/{len(results)} networks LIVE (verified against real sources at {results[0]['checked_at']}).")
    if degraded:
        print(f"DEGRADED (capability failure or source rate limit): {', '.join(degraded)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
