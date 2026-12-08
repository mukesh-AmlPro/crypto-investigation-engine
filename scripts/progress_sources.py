"""Read-only, bounded GitHub observations for the private progress dashboard."""
from datetime import datetime, timezone
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API = "https://api.github.com/repos/mukesh-AmlPro/crypto-investigation-engine"
WEB = "https://github.com/mukesh-AmlPro/crypto-investigation-engine"
ENDPOINTS = {
    "GitHub Actions": "/actions/runs?per_page=10",
    "Pull Requests": "/pulls?state=open&per_page=10",
    "Issues": "/issues?state=open&per_page=10",
    "Branches": "/branches?per_page=10",
    "Commits": "/commits?sha=main&per_page=10",
}


def observe(read=urlopen):
    token = os.environ.get("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "AMLPro-Progress"}
    result = {}
    for name, path in ENDPOINTS.items():
        try:
            request = Request(API + path, headers=headers)
            if token:
                request.add_unredirected_header("Authorization", "Bearer " + token)
            with read(request, timeout=5) as response:
                payload = json.load(response)
            if name == "GitHub Actions":
                records = [{"label": item["name"], "detail": item["conclusion"] or item["status"],
                            "url": f"{WEB}/actions/runs/{int(item['id'])}"}
                           for item in payload["workflow_runs"]]
            elif name in {"Pull Requests", "Issues"}:
                kind = "pull" if name == "Pull Requests" else "issues"
                records = [{"label": f"#{int(item['number'])} {item['title']}", "detail": item["state"],
                            "url": f"{WEB}/{kind}/{int(item['number'])}"}
                           for item in payload if "pull_request" not in item]
            elif name == "Branches":
                records = [{"label": item["name"], "detail": item["commit"]["sha"],
                            "url": f"{WEB}/commit/{item['commit']['sha']}"} for item in payload]
            else:
                records = [{"label": item["sha"][:12], "detail": item["commit"]["message"].splitlines()[0],
                            "url": f"{WEB}/commit/{item['sha']}"} for item in payload]
            result[name] = {"status": "Observed · recent results", "records": records,
                            "observed_at": datetime.now(timezone.utc).isoformat()}
        except HTTPError as exc:
            result[name] = {"status": f"Unavailable · HTTP {exc.code}", "records": []}
            if exc.code in (403, 429) and exc.headers and exc.headers.get("x-ratelimit-remaining") == "0":
                break
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, IndexError):
            result[name] = {"status": "Unavailable · source read failed", "records": []}
    return result
