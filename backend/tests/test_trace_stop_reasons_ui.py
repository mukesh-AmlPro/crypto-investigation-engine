"""Every truncation reason the trace backend can emit has a plain-language label in the dashboard."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_every_backend_truncation_reason_is_explained_in_the_ui():
    backend = (ROOT / "backend/app/intel/trace.py").read_text()
    reasons = set(re.findall(r'truncation_reasons\.append\(\s*"([a-z_]+)"', backend))
    reasons |= set(re.findall(r'"(provider_rate_limited|provider_error|[a-z]+_time_budget_exhausted)"', backend))
    assert {"repeated_cursor", "provider_record_limit", "trace_time_budget_exhausted"} <= reasons
    js = (ROOT / "frontend/intel.js").read_text()
    table = js[js.index("const STOP_REASON"):js.index("function stopReasons")]
    missing = sorted(r for r in reasons if f"{r}:" not in table)
    assert missing == [], f"reasons without a UI label: {missing}"
    assert "'Why it stopped'" in js and "duplicates_removed" in js
