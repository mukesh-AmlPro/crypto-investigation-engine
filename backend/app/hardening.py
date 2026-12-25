"""Production hardening: request context, security headers, CSRF, rate limiting,
configuration validation and readiness checks."""
import hmac
import json
import logging
import os
import re
import sys
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path

from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app import audit
from app.auth import COOKIE_NAME, CSRF_COOKIE_NAME, get_current_user
from app.crypto_utils import (AUDIT_SIGNING_KEY_ENV, ENCRYPTION_KEY_ENV, is_production,
                              validate_fernet_key)
from app.request_context import (client_ip, client_ip_var, method_var, path_var, request_id_var,
                                 user_agent_var, work_case_var)

access_logger = logging.getLogger("amlpro.access")
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_EXEMPT_PATHS = {
    "/api/v1/public/share/view",
    "/api/v1/public/evidence-submissions",  # expiring link secret in a header; no session cookie used
    "/api/v1/public/report-verify",  # stateless public signature check; no session used
    "/api/v1/public/attribution-corrections",  # public form; no session, reviewed before anything changes
    "/api/v1/public/scam-reports",  # public form; no session, stored as UNVERIFIED  # unauthenticated read-only viewer; changes no user data
    "/api/v1/auth/login",
    "/api/v1/auth/mfa/verify",
    "/api/v1/auth/password/recovery/request",
    "/api/v1/auth/login/code/request",
    "/api/v1/auth/login/code/verify",
    "/api/v1/auth/password/recovery/complete",
    "/api/v1/auth/signup",
    "/api/v1/auth/signup/verify",
    "/api/v1/auth/signup/resend",
}
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        try:
            payload = json.loads(message)
            if not isinstance(payload, dict):
                payload = {"message": message}
        except (TypeError, ValueError):
            payload = {"message": message}
        payload.setdefault("level", record.levelname)
        payload.setdefault("logger", record.name)
        payload.setdefault("time", self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging() -> None:
    root = logging.getLogger("amlpro")
    if getattr(root, "_amlpro_configured", False):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(os.getenv("AMLPRO_LOG_LEVEL", "INFO").upper())
    root.propagate = False
    root._amlpro_configured = True


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assigns a request ID, captures client context and writes an access log line."""

    async def dispatch(self, request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if REQUEST_ID_PATTERN.match(incoming) else uuid.uuid4().hex
        request_id_var.set(request_id)
        client_ip_var.set(client_ip(request))
        user_agent_var.set(request.headers.get("user-agent", ""))
        method_var.set(request.method)
        path_var.set(request.url.path)
        work_case_var.set(request.headers.get("x-amlpro-case", "")[:80])
        started = time.perf_counter()
        budget = None
        if request.url.path.startswith("/api/"):
            from app.chains.base import start_provider_call_budget
            budget = start_provider_call_budget()
        try:
            response = await call_next(request)
        except Exception as exc:
            access_logger.exception(json.dumps({"event": "unhandled_error", "request_id": request_id,
                                                "method": request.method, "path": request.url.path}))
            from app.control_centre import record_error
            record_error(request_id, request.method, request.url.path, type(exc).__name__)
            response = JSONResponse({"detail": "Internal server error", "request_id": request_id}, status_code=500)
        response.headers["X-Request-ID"] = request_id
        if budget is not None:
            response.headers["X-AMLPro-Provider-Calls"] = f"{budget.used}/{budget.limit}"
        access_logger.info(json.dumps({
            "event": "http_request", "request_id": request_id, "method": request.method,
            "path": request.url.path, "status": response.status_code,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            "client_ip": client_ip_var.get(),
        }))
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "no-referrer")
        headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if not path.startswith(DOCS_PATHS):
            headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        if path.startswith("/api/"):
            headers.setdefault("Cache-Control", "no-store")
            headers.setdefault("Pragma", "no-cache")
        elif path == "/" or path.startswith("/dashboard"):
            # Browsers must re-check the page and scripts on every load, so an update shows without a hard refresh.
            headers.setdefault("Cache-Control", "no-cache")
        if is_production():
            headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response


class CSRFMiddleware(BaseHTTPMiddleware):
    """Double-submit CSRF protection for cookie-authenticated state changes.

    Bearer-token API clients are not exposed to CSRF and are exempt. Browser
    sessions must echo the ``amlpro_csrf`` cookie in the ``X-CSRF-Token`` header.
    """

    async def dispatch(self, request: Request, call_next):
        if (request.method in UNSAFE_METHODS and request.url.path.startswith("/api/")
                and request.url.path not in CSRF_EXEMPT_PATHS
                and request.cookies.get(COOKIE_NAME)
                and not request.headers.get("authorization", "").lower().startswith("bearer ")):
            cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
            header = request.headers.get("x-csrf-token", "")
            if not cookie or not header or not hmac.compare_digest(cookie, header):
                audit.record_standalone("security.csrf_rejected", outcome="denied",
                                        details={"path": request.url.path, "method": request.method})
                return JSONResponse({"detail": "CSRF token missing or invalid"}, status_code=403)
        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-client limit for /api requests: a sliding window per process, plus a shared count across worker
    processes when more than one runs (app.shared_rate_limit)."""

    def __init__(self, app, limit_per_minute: int):
        super().__init__(app)
        self.limit = limit_per_minute
        self.hits: dict[str, deque] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        if self.limit <= 0 or not request.url.path.startswith("/api/"):
            return await call_next(request)
        key = client_ip(request)
        now = time.monotonic()
        window = self.hits[key]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= self.limit:
            return JSONResponse({"detail": "Rate limit exceeded. Slow down and retry shortly."},
                                status_code=429, headers={"Retry-After": "60"})
        window.append(now)
        if len(self.hits) > 50_000:  # bound memory under address-spoofing floods
            self.hits.clear()
        from app import shared_rate_limit
        if shared_rate_limit.enabled():
            from starlette.concurrency import run_in_threadpool
            if not await run_in_threadpool(shared_rate_limit.hit, key, self.limit):
                return JSONResponse({"detail": "Rate limit exceeded. Slow down and retry shortly."},
                                    status_code=429, headers={"Retry-After": "60"})
        return await call_next(request)


def api_rate_limit() -> int:
    raw = os.getenv("AMLPRO_API_RATE_LIMIT_PER_MINUTE")
    if raw is None:
        return 600 if is_production() else 0
    return int(raw)


def api_docs_enabled() -> bool:
    raw = os.getenv("AMLPRO_ENABLE_API_DOCS")
    if raw is None:
        return not is_production()
    return raw.strip().lower() in {"1", "true", "yes"}


def allowed_hosts() -> list[str]:
    return [h.strip() for h in os.getenv("AMLPRO_ALLOWED_HOSTS", "").split(",") if h.strip()]


def validate_runtime_config() -> dict[str, list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    production = is_production()
    encryption_key = os.getenv(ENCRYPTION_KEY_ENV, "").strip()
    signing_key = os.getenv(AUDIT_SIGNING_KEY_ENV, "").strip()
    if encryption_key and not validate_fernet_key(encryption_key):
        errors.append(f"{ENCRYPTION_KEY_ENV} is not a valid Fernet key")
    if signing_key and len(signing_key) < 32:
        errors.append(f"{AUDIT_SIGNING_KEY_ENV} must contain at least 32 characters")
    if encryption_key and signing_key and encryption_key == signing_key:
        errors.append("Encryption and audit signing keys must be different")
    if production:
        for name in ("AMLPRO_CASES_DB_PATH", "AMLPRO_EVIDENCE_DIR", ENCRYPTION_KEY_ENV, AUDIT_SIGNING_KEY_ENV):
            if not os.getenv(name, "").strip():
                errors.append(f"{name} is required in production")
        if not os.getenv("AMLPRO_AUDIT_CHECKPOINT_DIR", "").strip():
            warnings.append("AMLPRO_AUDIT_CHECKPOINT_DIR is not set; signed checkpoints are kept only in the database")
        if not allowed_hosts():
            warnings.append("AMLPRO_ALLOWED_HOSTS is not set; Host header validation is disabled")
        if os.getenv("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD"):
            warnings.append("AMLPRO_BOOTSTRAP_ADMIN_PASSWORD is still set; remove it after the first administrator exists")
        if os.getenv("AMLPRO_EVIDENCE_SCANNER", "none").strip().lower() in ("", "none"):
            warnings.append("AMLPRO_EVIDENCE_SCANNER is not configured; evidence uploads are not malware-scanned")
        if not os.getenv("AMLPRO_SMTP_HOST") or not os.getenv("AMLPRO_PASSWORD_RESET_URL"):
            warnings.append("SMTP/password reset URL not configured; password recovery emails will not be delivered")
        if os.getenv("AMLPRO_SUPER_ADMIN_RECOVERY_PASSWORD", ""):
            warnings.append("AMLPRO_SUPER_ADMIN_RECOVERY_PASSWORD is set: it is applied once per value, but remove it "
                            "after signing in so the recovery password does not stay in the deployment settings")
        workers = os.getenv("WEB_CONCURRENCY", "").strip()
        if workers.isdigit() and int(workers) > 1:
            from app import shared_rate_limit
            if not shared_rate_limit.enabled():
                warnings.append(f"WEB_CONCURRENCY is {workers} and AMLPRO_RATE_LIMIT_SHARED is off: the API rate limit is "
                                f"kept in each worker's memory, so the effective limit per client can be up to {workers} "
                                "times AMLPRO_API_RATE_LIMIT_PER_MINUTE. Sign-in throttling is stored in the database and is shared")
        evidence_dir = os.getenv("AMLPRO_EVIDENCE_DIR", "").strip()
        frontend_dir = Path(__file__).resolve().parents[2] / "frontend"
        if evidence_dir:
            resolved = Path(evidence_dir).resolve()
            if resolved == frontend_dir or frontend_dir in resolved.parents:
                errors.append("AMLPRO_EVIDENCE_DIR must not be inside the web-served frontend directory")
    return {"errors": errors, "warnings": warnings}


def enforce_runtime_config() -> None:
    result = validate_runtime_config()
    logger = logging.getLogger("amlpro.security")
    for warning in result["warnings"]:
        logger.warning(json.dumps({"event": "config_warning", "message": warning}))
    if result["errors"]:
        raise RuntimeError("Unsafe AMLPro configuration: " + "; ".join(result["errors"]))


def readiness() -> tuple[bool, dict]:
    checks: dict[str, str] = {}
    from app.db import connect
    from app.evidence_vault import vault_root
    try:
        with connect() as db:
            db.execute("SELECT 1").fetchone()
            audit.ensure_audit_schema(db)
        checks["database"] = "ok"
    except Exception as exc:
        checks["database"] = f"error: {type(exc).__name__}"
    try:
        root = vault_root()
        root.mkdir(parents=True, exist_ok=True)
        probe = root / f".ready-{uuid.uuid4().hex}"
        probe.write_bytes(b"ok")
        probe.unlink()
        checks["evidence_storage"] = "ok"
    except Exception as exc:
        checks["evidence_storage"] = f"error: {type(exc).__name__}"
    config = validate_runtime_config()
    checks["configuration"] = "ok" if not config["errors"] else "error"
    ok = all(value == "ok" for value in checks.values())
    return ok, {"status": "ready" if ok else "not_ready", "checks": checks,
                "warnings": len(config["warnings"])}


def audit_investigation_access(request: Request, user=Depends(get_current_user)):
    """Attribute every blockchain investigation API call to an analyst."""
    audit.record_standalone("investigation.api_access", actor=user, target_type="api",
                            target_id=request.url.path[:160], details={"method": request.method})
    return user
