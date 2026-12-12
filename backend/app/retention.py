"""Shared UTC retention-policy helpers for case and saved-investigation metadata.

The policy reuses AMLPRO_EVIDENCE_RETENTION_DAYS, the existing platform retention
setting, so this change adds no new retention duration or default.
"""
import os
from datetime import datetime, timedelta, timezone

DEFAULT_RETENTION_DAYS = 2555


def retention_days() -> int:
    try:
        value = int(os.getenv("AMLPRO_EVIDENCE_RETENTION_DAYS", str(DEFAULT_RETENTION_DAYS)))
    except (TypeError, ValueError):
        return DEFAULT_RETENTION_DAYS
    return value if value > 0 else DEFAULT_RETENTION_DAYS


def utc_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def retention_deadline(created_at: str, days: int | None = None) -> str:
    return (utc_datetime(created_at) + timedelta(days=days if days is not None else retention_days())).isoformat()


def retention_expired(retention_until: str, *, now: datetime | None = None) -> bool:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    try:
        return utc_datetime(retention_until) <= current.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return False
