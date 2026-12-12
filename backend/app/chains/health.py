"""Network health checks and live verification.

Status labels follow the master plan: a network is only LIVE after a real
check against its source succeeded; nothing is assumed from configuration.

    python -m app.chains.health          # verify every network against live sources
    python -m app.chains.health bitcoin  # one network
"""
import asyncio
import logging
import os
import json
import sys
import time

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


async def check(network: str, deep: bool = True) -> dict:
    adapter = get_adapter(network)
    started = time.monotonic()
    checks, latest, error = {}, None, None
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
            try:
                if capability == "history":
                    page = await adapter.history(sample, 5)  # small page: verification, not bulk download
                    if page.get("partial_source"):
                        checks[capability] = "partial: " + (page.get("coverage_note") or "fallback source")
                        continue
                else:
                    await adapter.balance(sample)
                checks[capability] = "ok"
            except NotConfigured as exc:
                checks[capability] = f"needs key: {exc}"
            except NotSupported:
                checks[capability] = "not supported"
            except ChainError as exc:
                checks[capability] = f"failed: {exc}"
            except Exception as exc:
                checks[capability] = f"failed: {type(exc).__name__}"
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
            "latency_ms": int((time.monotonic() - started) * 1000), "checks": checks, "error": error}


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
                "SELECT last_success_at FROM network_health WHERE network=?", (name,)
            ).fetchone()
            last_success_at = current["last_success_at"] if current else None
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
            result[name] = {"last_success_at": last_success_at, "events": events}
    return result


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
                await check_all(retry_offline=True)
            elif (due := _offline_due()):
                await check_all(due)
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
