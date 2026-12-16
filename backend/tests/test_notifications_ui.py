from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def test_bell_is_loaded_and_uses_scoped_apis_only():
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    js = (FRONTEND / "notifications.js").read_text(encoding="utf-8")
    assert '<script src="notifications.js" defer></script>' in html
    assert "/api/v1/monitoring/alerts?status=open" in js and "/api/v1/auth/signups" in js
    assert "/api/v1/labels/notifications?limit=8" in js
    assert "does not establish analyst reliance" in js
    assert "escapeHtml(n.title)" in js  # alert titles are never inserted as raw HTML
    assert "fetch(" not in js  # only the authenticated api() helper, no third-party calls
