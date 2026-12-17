"""Read-only smoke check of the public production site (launch item L8, public part).

GET requests only, no sign-in, no data written. Run by .github/workflows/production-smoke.yml after each
successful Railway deployment and on demand. Exits non-zero when a public page or endpoint is broken.

    AMLPRO_PUBLIC_URL=https://amlpro-intelligence.up.railway.app python scripts/production_smoke.py
"""
import json
import os
import sys
import urllib.request

BASE = os.getenv("AMLPRO_PUBLIC_URL", "https://amlpro-intelligence.up.railway.app").rstrip("/")
# Markers are structural ids or asset names, not marketing copy, so rewording a page does not break the check.
HOME_MARKER = 'id="searchForm"'
PAGES = {"/": HOME_MARKER, "/report": 'id="reportForm"', "/legal": 'id="limitations"', "/products/trace": "products.js",
         "/dashboard/": "AMLPro", "/dashboard/fundflow3d.bundle.js": "three"}


SIGNED_OUT_PROBES = ("/api/v1/auth/me", "/api/v1/intel/sanctions/screen/ethereum/0x0000000000000000000000000000000000000000")

def get(path, accept="text/html"):
    req = urllib.request.Request(BASE + path, headers={"Accept": accept, "User-Agent": "amlpro-production-smoke"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read().decode("utf-8", errors="replace")


def main() -> int:
    failures, report = [], {}
    for path, marker in PAGES.items():
        try:
            status, body = get(path)
            ok = status == 200 and marker in body
            report[path] = status
            if not ok:
                failures.append(f"{path}: HTTP {status}, marker {'found' if marker in body else 'missing'}")
        except Exception as exc:  # report every failure, then fail once
            failures.append(f"{path}: {type(exc).__name__}: {exc}")
    for path in ("/health", "/ready", "/api/v1/info", "/api/v1/public/networks"):
        try:
            status, body = get(path, "application/json")
            data = json.loads(body)
            report[path] = status
            if path == "/api/v1/info":
                report["persistent_storage"] = data.get("persistent_storage")
                if data.get("persistent_storage") is not True:
                    failures.append("/api/v1/info: persistent_storage is not true (data would be lost on redeploy)")
            if path == "/api/v1/public/networks":
                items = data.get("items") or []
                counts = {}
                for n in items:
                    counts[n.get("live_status")] = counts.get(n.get("live_status"), 0) + 1
                report["networks"] = len(items)
                report["network_status"] = counts
                report["not_live"] = [{"id": n.get("id"), "status": n.get("live_status"), "checked_at": n.get("checked_at"),
                                       "limitations": n.get("limitations")} for n in items if n.get("live_status") != "LIVE"]
                if len(items) < 30:
                    failures.append(f"/api/v1/public/networks: only {len(items)} networks")
        except Exception as exc:
            failures.append(f"{path}: {type(exc).__name__}: {exc}")
    # Signed-out requests to GET routes that need a session must answer exactly 401. (A POST-only route such as
    # /api/v1/intel/screen answers 405 to GET before authentication runs, which proves nothing about sign-in.)
    report["signed_out_api"] = {}
    for path in SIGNED_OUT_PROBES:
        try:
            status, _ = get(path, "application/json")
            report["signed_out_api"][path] = status
            failures.append(f"{path} answered {status} without sign-in")
        except urllib.error.HTTPError as exc:
            report["signed_out_api"][path] = exc.code
            if exc.code != 401:
                failures.append(f"{path} without sign-in returned {exc.code}, expected 401")
        except Exception as exc:
            failures.append(f"{path}: {type(exc).__name__}: {exc}")
    print(json.dumps({"base": BASE, **report}, indent=2))
    for f in failures:
        print("FAIL", f)
    print("PRODUCTION SMOKE:", "PASSED" if not failures else f"FAILED ({len(failures)})")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
