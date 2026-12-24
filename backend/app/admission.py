"""Admission control for heavy requests on a free-tier server (roadmap S11.7.02).

Traces, cross-chain checks, canvas expansions, history exports and report generation can each run for many seconds
and fan out to many provider calls. On a small free instance a burst of them slows every page down for everyone.
Each worker process therefore runs at most AMLPRO_MAX_CONCURRENT_HEAVY_REQUESTS (default 4) of them at once. A
request that finds every slot busy waits up to AMLPRO_HEAVY_QUEUE_SECONDS (default 5) for one to free up and is then
answered 503 with Retry-After, before any provider is called and without using the caller's monthly quota (metering
runs inside the route, after admission). Light requests (pages, status, sign-in) are never queued.
"""
from __future__ import annotations

import asyncio
import os
import re
import threading
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

HEAVY = [
    ("POST", re.compile(r"^/api/v1/intel/(trace|crosschain)$")),
    ("POST", re.compile(r"^/api/v1/intel/flow/")),
    ("POST", re.compile(r"^/api/v1/intel/history/export$")),
    ("POST", re.compile(r"^/api/v1/intel/reports/wallet$")),
    ("POST", re.compile(r"^/api/v1/tokens/trace$")),
    ("GET", re.compile(r"^/api/v1/cases/[^/]+/report$")),
    ("POST", re.compile(r"^/api/v1/cases/[^/]+/report/release$")),
    ("GET", re.compile(r"^/api/v1/cases/[^/]+/bundle$")),
    ("POST", re.compile(r"^/api/v1/monitoring/watches/[^/]+/reconcile$")),
    ("GET", re.compile(r"^/api/v1/intel/provider-agreement/")),
    ("GET", re.compile(r"^/api/v1/intel/completeness/")),
    ("GET", re.compile(r"^/api/v1/intel/history-sync/")),
]


def _int_env(name: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(os.getenv(name, "").strip() or default)))
    except ValueError:
        return default


def limit() -> int:
    return _int_env("AMLPRO_MAX_CONCURRENT_HEAVY_REQUESTS", 4, 1, 64)


def queue_seconds() -> float:
    return float(_int_env("AMLPRO_HEAVY_QUEUE_SECONDS", 5, 0, 60))


def is_heavy(method: str, path: str) -> bool:
    return any(method.upper() == m and pattern.search(path) for m, pattern in HEAVY)


class _Slots:
    def __init__(self):
        self.lock = threading.Lock()
        self.in_flight = 0
        self.admitted = 0
        self.refused = 0
        self.last_refused_at: float | None = None

    def try_acquire(self, cap: int) -> bool:
        with self.lock:
            if self.in_flight < cap:
                self.in_flight += 1
                self.admitted += 1
                return True
            return False

    def release(self) -> None:
        with self.lock:
            self.in_flight = max(0, self.in_flight - 1)

    def refuse(self) -> None:
        with self.lock:
            self.refused += 1
            self.last_refused_at = time.time()


SLOTS = _Slots()


def status() -> dict:
    return {"limit_per_worker": limit(), "queue_seconds": queue_seconds(), "in_flight": SLOTS.in_flight,
            "admitted_since_start": SLOTS.admitted, "refused_since_start": SLOTS.refused,
            "last_refused_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(SLOTS.last_refused_at))
            if SLOTS.last_refused_at else None,
            "note": "Per worker process since it started. Heavy requests are traces, cross-chain checks, canvas "
                    "expansions, history exports and reports."}


class AdmissionMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not is_heavy(request.method, request.url.path):
            return await call_next(request)
        cap, deadline = limit(), time.monotonic() + queue_seconds()
        while not SLOTS.try_acquire(cap):
            if time.monotonic() >= deadline:
                SLOTS.refuse()
                return JSONResponse(status_code=503, headers={"Retry-After": "15"}, content={"detail": {
                    "code": "server_busy",
                    "message": "AMLPro is running as many heavy investigations as this free server allows. Nothing was "
                               "started and no search was counted; try again in a few seconds."}})
            await asyncio.sleep(0.05)
        try:
            return await call_next(request)
        finally:
            SLOTS.release()
