"""Real Chromium smoke tests for the public site and authenticated dashboard shell."""
import os

from playwright.sync_api import sync_playwright

BASE_URL = os.getenv("AMLPRO_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def main() -> None:
    page_errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda error: page_errors.append(str(error)))

        home = page.goto(BASE_URL + "/", wait_until="networkidle", timeout=30_000)
        assert home is not None and home.status == 200, "Public homepage did not load"
        assert "AMLPro" in page.title(), f"Unexpected homepage title: {page.title()}"
        assert page.locator('a[href="/dashboard/"]').count() > 0, "Homepage has no dashboard entry point"

        dashboard = page.goto(BASE_URL + "/dashboard/", wait_until="networkidle", timeout=30_000)
        assert dashboard is not None and dashboard.status == 200, "Investigator dashboard did not load"
        assert page.title() == "AMLPro Crypto Investigator", f"Unexpected dashboard title: {page.title()}"
        assert page.locator("#authScreen").is_visible(), "Unauthenticated visitor should see the secure sign-in screen"
        assert page.get_by_role("heading", name="Sign in").is_visible()
        assert page.locator("#loginForm").is_visible()
        assert page.locator("#loginEmail").is_visible()
        assert page.locator("#loginPassword").is_visible()
        assert page.locator("#loginButton").is_enabled()

        csp = dashboard.headers.get("content-security-policy", "")
        assert "default-src 'self'" in csp, "Dashboard CSP header is missing or too permissive"
        assert dashboard.headers.get("x-frame-options") == "DENY", "Dashboard framing protection is missing"

        for asset in ("app.js", "intel.js", "history.js", "shell.js"):
            response = page.request.get(f"{BASE_URL}/dashboard/{asset}")
            assert response.status == 200, f"Dashboard asset failed: {asset} ({response.status})"

        health = page.request.get(BASE_URL + "/health")
        assert health.status == 200 and health.json().get("status") == "healthy"
        ready = page.request.get(BASE_URL + "/ready")
        assert ready.status == 200 and ready.json().get("status") == "ready"

        auth_me = page.request.get(BASE_URL + "/api/v1/auth/me")
        assert auth_me.status == 401, f"Unauthenticated session lookup should reject access, got {auth_me.status}"
        protected = page.request.get(BASE_URL + "/api/v1/cases")
        assert protected.status == 401, f"Unauthenticated cases API should reject access, got {protected.status}"

        page.set_viewport_size({"width": 390, "height": 844})
        page.reload(wait_until="networkidle", timeout=30_000)
        assert page.locator("#authScreen").is_visible(), "Mobile dashboard lost its sign-in screen"
        overflow = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
        assert not overflow, "Mobile dashboard has horizontal page overflow"

        assert not page_errors, "Browser JavaScript errors: " + " | ".join(page_errors)
        print("PASS: public homepage, dashboard, sign-in shell, security headers, protected API, readiness and mobile layout")
        browser.close()


if __name__ == "__main__":
    main()
