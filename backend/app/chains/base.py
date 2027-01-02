"""Common adapter framework for every supported blockchain.

Adapters return *normalised* records so that wallet intelligence, tracing,
risk and reporting work the same way on every chain. Every record carries
its source and retrieval time (provenance). Adapters never fabricate data:
when a source cannot answer, they raise a typed error.
"""
import asyncio
import functools
import inspect
import os
import re
import time
from contextvars import ContextVar
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any

import httpx

from app.chains.validation import validate

USER_AGENT = "AMLPro-Crypto-Investigator/0.9 (read-only investigation)"



_TOKENISH = re.compile(r"[A-Za-z0-9_\-]{24,}")


def provider_message(response) -> str | None:
    """The short reason a provider gave in a JSON error body ({"error": {"message": ...}}, {"message": ...} or
    {"error": "..."}), so a refusal is reported as the provider stated it rather than guessed. Long token-like
    strings are masked so a key echoed back by a provider never reaches a message; capped at 160 characters."""
    try:
        body = response.json()
    except ValueError:
        return None
    if not isinstance(body, dict):
        return None
    error = body.get("error")
    message = (error.get("message") if isinstance(error, dict) else error if isinstance(error, str) else None) \
        or (body.get("message") if isinstance(body.get("message"), str) else None)
    if not message:
        return None
    return _TOKENISH.sub("[redacted]", " ".join(str(message).split()))[:160] or None

class ChainError(Exception):
    status_code = 502
    code = "source_error"


class InvalidCursor(ChainError):
    status_code = 400
    code = "invalid_cursor"


def decode_json_cursor(cursor: str | None, *, object_only: bool = True):
    """Decode an opaque URL-safe JSON object cursor without silently restarting history."""
    import base64
    import json

    if not cursor:
        return {}
    if not isinstance(cursor, str) or len(cursor) > 2000:
        raise InvalidCursor("History cursor is invalid or too large")
    try:
        raw = base64.b64decode(cursor.encode("ascii"), altchars=b"-_", validate=True)
        value = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise InvalidCursor("History cursor is malformed") from exc
    if object_only and not isinstance(value, dict):
        raise InvalidCursor("History cursor must contain an object")
    if not object_only and not isinstance(value, (dict, str, int)):
        raise InvalidCursor("History cursor has an unsupported value type")
    return value


class SourceUnavailable(ChainError):
    status_code = 502
    code = "source_unavailable"


class RateLimited(ChainError):
    status_code = 429
    code = "rate_limited"


class NotFound(ChainError):
    status_code = 404
    code = "not_found"


class NotSupported(ChainError):
    status_code = 501
    code = "not_supported"


class NotConfigured(ChainError):
    status_code = 503
    code = "not_configured"


class ProviderBudgetExceeded(SourceUnavailable):
    """The request used its whole provider-call budget; it stops instead of calling providers without limit."""
    status_code = 503
    code = "provider_budget_exhausted"


# Zero-spend ceiling (S1.16): every outbound provider attempt in one API request, retries included, counts
# against one budget shared by all tasks of that request. When it is used up the work stops with a clear
# error instead of calling free providers until they block AMLPro. Cache hits are free and not counted.
DEFAULT_PROVIDER_CALL_BUDGET = 1000


def provider_call_budget_limit() -> int:
    raw = os.getenv("AMLPRO_PROVIDER_CALL_BUDGET_PER_REQUEST", "").strip()
    try:
        value = int(raw) if raw else DEFAULT_PROVIDER_CALL_BUDGET
    except ValueError:
        value = DEFAULT_PROVIDER_CALL_BUDGET
    return max(1, min(value, 20000))


class ProviderCallBudget:
    def __init__(self, limit: int):
        self.limit = int(limit)
        self.used = 0

    def consume(self, name: str, host: str | None = None) -> None:
        if self.used >= self.limit:
            _limit_event(host or name, "budget_exhausted")
            raise ProviderBudgetExceeded(
                f"This request reached its limit of {self.limit} provider calls before {name} could be asked; "
                "narrow the search (fewer hops or pages) and try again. Nothing was billed.")
        self.used += 1


def _limit_event(host: str, kind: str) -> None:
    """Record a provider quota event for the Control centre (S11.7.01); never raises."""
    try:
        from app import provider_limits
        provider_limits.record(host, kind)
    except Exception:  # noqa: BLE001
        pass


_CALL_BUDGET: ContextVar[ProviderCallBudget | None] = ContextVar("amlpro_provider_call_budget", default=None)


def start_provider_call_budget(limit: int | None = None) -> ProviderCallBudget:
    """Start a budget for the current request; child tasks and threads share the same object."""
    budget = ProviderCallBudget(provider_call_budget_limit() if limit is None else limit)
    _CALL_BUDGET.set(budget)
    return budget


def current_provider_call_budget() -> ProviderCallBudget | None:
    return _CALL_BUDGET.get()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ts_iso(value: Any) -> str | None:
    """Convert unix seconds/milliseconds or ISO strings to ISO-8601 UTC."""
    if value in (None, "", 0):
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        number = float(value)
        if number > 1e12:
            number /= 1000
        return datetime.fromtimestamp(number, timezone.utc).isoformat()
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
    except ValueError:
        return None


def safe_cell(value: Any) -> Any:
    """Text from a chain or a source, such as a token name, that a spreadsheet must not run as a formula. A plain number keeps its form."""
    text = str(value) if value is not None else ""
    head = text.lstrip(" ")[:1]
    return "'" + text if head in ("=", "+", "-", "@", "\t", "\r", "\n", "\uff1d", "\uff0b", "\uff0d", "\uff20") and not re.fullmatch(r"-?\d+(?:\.\d+)?", text) else value


def scaled(raw: Any, decimals: int) -> str | None:
    if raw is None or raw == "":
        return None
    text = str(raw)
    try:
        if len(text) <= 28:
            value = Decimal(text) / (Decimal(10) ** decimals)
            return format(value.normalize(), "f") if value else "0"
        # Large token supplies have up to 78 digits; the default precision of 28 digits would round them (S2.16.03).
        value = Decimal(text)
        if not value.is_finite() or abs(value.adjusted()) > 400:
            return None
        with localcontext() as context:
            context.prec = max(28, len(value.as_tuple().digits) + 2)
            return format(value.scaleb(-decimals).normalize(), "f") if value else "0"
    except InvalidOperation:
        return None


MAX_TOKEN_DECIMALS = 36


def token_decimals(*candidates: Any) -> int | None:
    """The first provider-reported decimals value that is a whole number from 0 to 36, else None (S2.16.03).

    Providers sometimes omit decimals or return text; treating a missing value as 0 would silently show raw
    base units as whole tokens (a 6-decimal USDT transfer of 1 would read as 1,000,000)."""
    for value in candidates:
        if value is None or value == "" or isinstance(value, bool):
            continue
        try:
            number = Decimal(str(value).strip())
        except InvalidOperation:
            continue
        if number == number.to_integral_value() and 0 <= number <= MAX_TOKEN_DECIMALS:
            return int(number)
    return None


def token_transfer_quality(item: dict, raw: Any, decimals: int | None) -> dict:
    """Mark a token row whose amount could not be scaled: amount stays empty and the raw base units are kept."""
    if decimals is None and raw not in (None, ""):
        item["amount"] = None
        item["raw_amount"] = str(raw)
        item["data_quality"] = ["decimals_unknown"]
    return item


_EVM_ADDRESS = re.compile(r"(?<![0-9a-zA-Z])0[xX][0-9a-fA-F]{40}(?![0-9a-zA-Z])")


def one_form(address):
    """EVM addresses in lower case, the form AMLPro stores. Explorers answer in checksum case and nodes in lower case, so
    without this one wallet or token counts as two. Other address formats are case-sensitive and stay as they are."""
    if isinstance(address, str) and len(address) == 42 and address[:2] in ("0x", "0X"):
        return address.lower()
    return address


def address_key(value: str | None) -> str | None:
    """Compare 0x hex values without case, including short forms. Preserve Base58 spelling."""
    return value.lower() if value and re.fullmatch(r"0[xX][0-9a-fA-F]+", value) else value


def one_form_text(text: str) -> str:
    """The same for every EVM address inside a stored key, so records saved before one_form still match."""
    return _EVM_ADDRESS.sub(lambda m: m.group().lower(), text)


FAILED_STATUSES = {"failed", "error", "reverted"}  # a transaction on the ledger that moved no value


def rounded(value, places: int):
    """Round to a number of decimal places. Spam tokens report amounts of 30 digits and more; the default precision of 28 digits then raises
    an error, which used to end a whole trace."""
    if not value.is_finite():
        return value
    with localcontext() as context:
        context.prec = max(28, len(value.as_tuple().digits) + abs(value.as_tuple().exponent) + places + 2)
        return value.quantize(Decimal(1).scaleb(-places))


def transfer(network: str, tx_hash: str, *, from_address: str | None, to_address: str | None,
             amount: str | None, asset: str, timestamp: str | None = None, block: Any = None,
             contract: str | None = None, fee: str | None = None, status: str | None = None,
             kind: str = "native", source: str = "", address: str | None = None) -> dict:
    """One normalised value movement. ``direction`` is relative to ``address``."""
    from_address, to_address, contract = one_form(from_address), one_form(to_address), one_form(contract)
    direction = None
    if address:
        a, f, t = map(address_key, (address, from_address, to_address))
        direction = "self" if f == a and t == a else "out" if f == a else "in" if t == a else "related"
        if str(status or "").lower() in FAILED_STATUSES:
            direction = "failed"  # listed, but nothing moved: sums, counterparties and traces only use "in" and "out"
    return {
        "network": network, "tx_hash": tx_hash, "timestamp": timestamp, "block": block,
        "from_address": from_address, "to_address": to_address, "amount": amount,
        "asset": asset, "contract": contract, "kind": kind, "fee": fee, "status": status,
        "direction": direction, "source": source,
    }


class _TTLCache:
    def __init__(self, ttl: float = 60.0, max_items: int = 2000):
        self.ttl, self.max_items, self.items = ttl, max_items, {}

    def get(self, key):
        hit = self.items.get(key)
        if hit and time.monotonic() - hit[0] < self.ttl:
            return hit[1]
        self.items.pop(key, None)
        return None

    def read_at(self, key) -> str:
        """When the kept answer was really read."""
        return self.items[key][2]

    def put(self, key, value):
        if len(self.items) >= self.max_items:
            self.items.clear()
        self.items[key] = (time.monotonic(), value, now_iso())


CACHE = _TTLCache(float(os.getenv("AMLPRO_CHAIN_CACHE_SECONDS", "60")))
SOURCE_SECONDS = 18  # one source may take this long, retries included, before the next one is asked


async def in_time(work, name: str):
    """The answer of a source that has a successor. A source that hangs counts as unavailable."""
    try:
        return await asyncio.wait_for(work, timeout=SOURCE_SECONDS)
    except asyncio.TimeoutError as exc:
        raise SourceUnavailable(f"{name}: deadline exceeded, no answer within {SOURCE_SECONDS} seconds") from exc


_KEPT: ContextVar[list | None] = ContextVar("amlpro_kept_answers", default=None)  # read times of the cached parts of the running answer


def _with_age(method):
    """An answer that rests on cached parts is as old as its oldest part; it says so instead of claiming the present time."""
    @functools.wraps(method)
    async def answer(*args, **kwargs):
        outer, times = _KEPT.get(), []
        token = _KEPT.set(times)
        try:
            result = await method(*args, **kwargs)
        finally:
            _KEPT.reset(token)
            if outer is not None:
                outer.extend(times)
        if times and isinstance(result, dict) and result.get("retrieved_at"):
            oldest = min(times)
            seconds = (datetime.fromisoformat(now_iso()) - datetime.fromisoformat(oldest)).total_seconds()
            result = {**result, "retrieved_at": oldest, "from_cache": {"parts": len(times), "oldest_seconds": max(0, int(seconds))}}
        return result
    return answer


PACING = True        # tests switch pacing and retry sleeps off
# Shared provider limits that apply across every network using the host (one key, one quota):
# Etherscan API V2 free keys allow 3 calls per second in total.
HOST_MIN_INTERVAL = {
    "mempool.space": 0.25,  # limits are not published and repeat offenders are banned; used only for trace checks
    "api.blockscout.com": 0.21,  # free plan: 5 requests per second (docs.blockscout.com/rate-limits, read 2026-12-24)
    "api.etherscan.io": float(os.getenv("AMLPRO_ETHERSCAN_MIN_INTERVAL_SECONDS", "0.36")),
}
RETRY_DELAY_SCALE = 1.0
_HOST_STATE: dict[str, list] = {}  # host -> [asyncio.Lock, last_request_monotonic]


async def _pace(host: str, min_interval: float) -> None:
    """Space requests to one host so free public tiers are not exceeded."""
    if min_interval <= 0 or not PACING:
        return
    state = _HOST_STATE.setdefault(host, [asyncio.Lock(), 0.0])
    try:
        async with state[0]:
            wait = state[1] + min_interval - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            state[1] = time.monotonic()
    except RuntimeError:  # lock bound to another event loop (tests / CLI re-runs)
        _HOST_STATE[host] = [asyncio.Lock(), time.monotonic()]
TRANSPORT: httpx.AsyncBaseTransport | None = None  # tests inject a MockTransport

# Per-host circuit breaker: after BREAKER_THRESHOLD consecutive failed requests a host is
# skipped for BREAKER_COOLDOWN seconds, so callers fail over quickly instead of waiting
# on timeouts. Only transport errors, 5xx and rate limits count; 4xx answers do not.
BREAKER_THRESHOLD = int(os.getenv("AMLPRO_BREAKER_THRESHOLD", "5"))
BREAKER_COOLDOWN = float(os.getenv("AMLPRO_BREAKER_COOLDOWN_SECONDS", "60"))
_BREAKER: dict[str, list] = {}  # host -> [consecutive_failures, open_until_monotonic]


def breaker_state() -> dict:
    """Snapshot for health pages: hosts with recent failures and whether they are open."""
    t = time.monotonic()
    return {host: {"consecutive_failures": f, "open": until > t, "retry_in_seconds": max(0, round(until - t))}
            for host, (f, until) in _BREAKER.items() if f}


def _breaker_open(host: str) -> bool:
    state = _BREAKER.get(host)
    return bool(state and state[1] > time.monotonic())


def _breaker_record(host: str, ok: bool) -> None:
    if ok:
        _BREAKER.pop(host, None)
        return
    state = _BREAKER.setdefault(host, [0, 0.0])
    state[0] += 1
    if state[0] >= BREAKER_THRESHOLD:
        state[1] = time.monotonic() + BREAKER_COOLDOWN
        _limit_event(host, "circuit_open")


def history_coverage_confidence(complete_history: Any, next_cursor: Any) -> dict:
    """Describe page-level history coverage from provider metadata without claiming full-chain completeness."""
    cursor_present = isinstance(next_cursor, str) and bool(next_cursor.strip())
    cursor_malformed = next_cursor is not None and not cursor_present
    valid_complete = type(complete_history) is bool
    evidence = []
    warnings = []
    if cursor_present:
        evidence.append("next_cursor_present")
    elif cursor_malformed:
        evidence.append("next_cursor_malformed")
        warnings.append("next_cursor is not a nonempty string")
    if valid_complete:
        evidence.append("provider_complete_history_true" if complete_history else "provider_complete_history_false")
    elif complete_history is not None:
        warnings.append("complete_history is not a boolean")

    if valid_complete and complete_history and cursor_present:
        status = "CONFLICTING_METADATA"
        warnings.append("provider marked the page complete while also returning a continuation cursor")
    elif valid_complete and complete_history and cursor_malformed:
        status = "UNVERIFIED"
    elif (valid_complete and not complete_history) or cursor_present:
        status = "PARTIAL"
    elif valid_complete and complete_history:
        status = "PROVIDER_REPORTED_COMPLETE"
    else:
        status = "UNVERIFIED"

    return {
        "schema_version": 1,
        "status": status,
        "provider_complete_history": complete_history if valid_complete else None,
        "next_cursor_present": cursor_present,
        "next_cursor_state": "malformed" if cursor_malformed else "present" if cursor_present else "absent",
        "evidence_basis": evidence,
        "warnings": warnings,
        "note": "Page-level provider evidence only; this does not establish complete blockchain history.",
    }


class ChainAdapter:
    id = ""
    name = ""
    symbol = ""
    decimals = 0
    family = ""
    capabilities: tuple = ("validate", "balance", "history", "transaction")
    history_note = ""
    sources: list[dict] = []
    env_url = ""
    default_url = ""
    api_key_env = ""
    min_interval = 0.0          # seconds between requests to this adapter's hosts (free tiers)
    min_interval_with_key = 0.0

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        for name in ("balance", "history", "transaction"):
            if inspect.iscoroutinefunction(cls.__dict__.get(name)):
                setattr(cls, name, _with_age(cls.__dict__[name]))

    def __init__(self):
        self.base_url = (os.getenv(self.env_url, "") if self.env_url else "").strip().rstrip("/") or self.default_url
        self.api_key = os.getenv(self.api_key_env, "").strip() if self.api_key_env else ""
        self.timeout = float(os.getenv("AMLPRO_CHAIN_TIMEOUT_SECONDS", "20"))

    # ------------------------------------------------------------ helpers
    def validate(self, address: str) -> str:
        return validate(self.id, address)

    def source_name(self) -> str:
        return self.sources[0]["name"] if self.sources else self.base_url

    def headers(self) -> dict:
        return {"User-Agent": USER_AGENT, "Accept": "application/json"}

    async def request(self, method: str, url: str, *, params: dict | None = None,
                      json: Any = None, headers: dict | None = None, cache: bool = True,
                      not_found_ok: bool = False, source: str | None = None,
                      timeout: float | None = None, attempts: int = 3) -> Any:
        name = source or self.source_name()
        key = (method, url, repr(sorted((params or {}).items())), repr(json))
        if cache and (hit := CACHE.get(key)) is not None:
            if (times := _KEPT.get()) is not None:
                times.append(CACHE.read_at(key))
            return hit
        merged = {**self.headers(), **(headers or {})}
        host = httpx.URL(url).host
        interval = max(self.min_interval_with_key if self.api_key else self.min_interval, HOST_MIN_INTERVAL.get(host, 0.0))
        if _breaker_open(host):
            raise SourceUnavailable(f"{name} is temporarily skipped after repeated failures (circuit open); retry later")
        try:
            data = await self._send(method, url, params, json, merged, host, interval, name, not_found_ok,
                                    timeout, max(1, min(int(attempts), 3)))
        except ProviderBudgetExceeded:
            raise  # our own ceiling, not a provider failure: the host's circuit breaker is not charged
        except (SourceUnavailable, RateLimited):
            _breaker_record(host, False)
            raise
        _breaker_record(host, True)
        if cache and data is not None:
            CACHE.put(key, data)
        return data

    async def _send(self, method, url, params, json, merged, host, interval, name, not_found_ok,
                    timeout=None, attempts=3):
        last_error = None
        budget = _CALL_BUDGET.get()
        for attempt in range(attempts):
            if budget is not None:
                budget.consume(name, host)
            await _pace(host, interval)
            try:
                async with httpx.AsyncClient(timeout=timeout or self.timeout, transport=TRANSPORT,
                                             follow_redirects=True) as client:
                    response = await client.request(method, url, params=params, json=json, headers=merged)
            except httpx.HTTPError as exc:
                last_error = exc
                await asyncio.sleep(0.5 * (attempt + 1) * RETRY_DELAY_SCALE)
                continue
            if response.status_code == 429 and attempt < attempts - 1:
                retry_after = response.headers.get("retry-after", "")
                delay = float(retry_after) if retry_after.replace(".", "", 1).isdigit() else 1.5 * (attempt + 1)
                await asyncio.sleep(min(delay, 8) * RETRY_DELAY_SCALE)
                continue
            if response.status_code in (429, 430):
                _limit_event(host, "rate_limited")
                raise RateLimited(f"{name}: rate limit reached or IP temporarily blocked (HTTP {response.status_code}); retry later or add an API key")
            if response.status_code == 404:
                if not_found_ok:
                    return None
                raise NotFound(f"Not found on {name}")
            if response.status_code in (401, 403):
                detail = provider_message(response)
                raise NotConfigured(f"{name} rejected the request (HTTP {response.status_code}: "
                                    + (f"provider said: {detail})" if detail else "API key missing/invalid or bot protection)"))
            if response.status_code >= 500:
                last_error = SourceUnavailable(f"{name} returned HTTP {response.status_code}")
                await asyncio.sleep(0.5 * (attempt + 1) * RETRY_DELAY_SCALE)
                continue
            if response.status_code >= 400:
                detail = provider_message(response)
                raise SourceUnavailable(f"{name} returned HTTP {response.status_code}" + (f" (provider said: {detail})" if detail else ""))
            try:
                data = response.json()
            except ValueError as exc:
                raise SourceUnavailable(f"{name} returned invalid JSON") from exc
            return data
        raise SourceUnavailable(f"{name} is unreachable ({type(last_error).__name__})")

    def provenance(self, url: str | None = None) -> dict:
        return {"source": self.source_name(), "source_url": url or self.base_url, "retrieved_at": now_iso()}

    # ------------------------------------------------------------ interface
    async def status(self) -> dict:
        raise NotSupported("Status check not implemented")

    async def balance(self, address: str) -> dict:
        raise NotSupported(f"Balance lookup is not available for {self.name}")

    async def history(self, address: str, limit: int = 50, cursor: str | None = None) -> dict:
        raise NotSupported(f"Address history is not available for {self.name}")

    async def transaction(self, tx_hash: str) -> dict:
        raise NotSupported(f"Transaction lookup is not available for {self.name}")

    async def block(self, height: int) -> dict:
        raise NotSupported(f"Block lookup is not available for {self.name}")

    # ------------------------------------------------------------ result builders
    def block_result(self, requested_height: int, *, height, block_hash, timestamp, previous_hash, transaction_count,
                     transaction_hashes=None) -> dict:
        if not isinstance(block_hash, str) or not re.fullmatch(r"(?:0x)?[0-9a-fA-F]{64}", block_hash):
            raise SourceUnavailable("The selected provider returned an invalid block hash")
        if type(height) is not int or height != requested_height:
            raise SourceUnavailable("The selected provider returned a different or invalid block height")
        if previous_hash is not None and (
                not isinstance(previous_hash, str) or not re.fullmatch(r"(?:0x)?[0-9a-fA-F]{64}", previous_hash)):
            raise SourceUnavailable("The selected provider returned an invalid previous block hash")
        if type(transaction_count) is not int or transaction_count < 0:
            transaction_count = None
        try:
            observed_at = ts_iso(timestamp)
        except (OverflowError, OSError, ValueError) as exc:
            raise SourceUnavailable("The selected provider returned an invalid block timestamp") from exc
        hashes = []
        for value in (transaction_hashes or [])[:25]:
            if isinstance(value, str) and re.fullmatch(r"(?:0x)?[0-9a-fA-F]{64}", value):
                bare = value.lower().removeprefix("0x")
                hashes.append("0x" + bare if self.family == "EVM" else bare)
        hashes = list(dict.fromkeys(hashes))
        return {"network": self.id, "height": height, "block_hash": block_hash.lower(),
                "previous_hash": previous_hash.lower() if previous_hash else None, "timestamp": observed_at,
                "transaction_count": transaction_count, "transaction_hashes": hashes,
                "source": self.source_name(), "retrieved_at": now_iso(),
                "coverage_note": "Provider-observed block summary. Finality and individual transactions are not verified here."}

    def balance_result(self, address: str, amount: str | None, *, tokens: list | None = None,
                       url: str | None = None, extra: dict | None = None) -> dict:
        return {"network": self.id, "address": address, "asset": self.symbol, "balance": amount,
                "tokens": tokens or [], **(extra or {}), **self.provenance(url)}

    def history_result(self, address: str, items: list, *, next_cursor: str | None = None,
                       complete: bool | None = None, url: str | None = None, note: str = "") -> dict:
        from app.intel.poisoning import annotate  # local: keeps chains importable without intel
        flagged = annotate(address, items)
        coverage_confidence = history_coverage_confidence(complete, next_cursor)
        return {"network": self.id, "address": address, "items": items, "count": len(items),
                "next_cursor": next_cursor, "complete_history": complete, "coverage_confidence": coverage_confidence,
                "flagged_spam": flagged, "coverage_note": note or self.history_note, **self.provenance(url)}

    def tx_result(self, tx_hash: str, *, timestamp=None, block=None, status=None, fee=None,
                  transfers: list | None = None, url: str | None = None, extra: dict | None = None) -> dict:
        return {"network": self.id, "tx_hash": tx_hash, "timestamp": timestamp, "block": block,
                "status": status, "fee": fee, "fee_asset": self.symbol, "transfers": transfers or [],
                **(extra or {}), **self.provenance(url)}
