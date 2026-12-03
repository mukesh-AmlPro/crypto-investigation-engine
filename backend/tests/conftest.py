"""Shared test authentication for endpoint behavior tests.

Dedicated authentication/security-perimeter tests exercise the real session
implementation. Other API tests focus on endpoint validation and provider logic
and receive an explicit test-only authenticated analyst dependency override.
"""
import pytest

from app.auth import get_current_user
from app.main import app


@pytest.fixture(autouse=True)
def authenticated_api_test_context(request):
    filename = str(request.node.fspath)
    if filename.endswith(("test_auth.py", "test_security_perimeter.py")) or request.node.name == "test_case_endpoints_require_authenticated_session":
        yield
        return

    app.dependency_overrides[get_current_user] = lambda: {
        "id": "admin-1",
        "email": "admin@example.test",
        "display_name": "Test Admin",
        "role": "admin",
        "is_active": True,
        "created_at": "2026-01-01T00:00:00+00:00",
    }
    try:
        yield
    finally:
        app.dependency_overrides.pop(get_current_user, None)
