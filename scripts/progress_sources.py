"""Read-only, bounded GitHub observations for the private progress dashboard."""
from datetime import datetime, timedelta, timezone
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

HOME_MARKER = b'id="heroFlow"'  # structural id on the public homepage (not copy that may be reworded)

API = "https://api.github.com/repos/mukesh-AmlPro/crypto-investigation-engine"
WEB = "https://github.com/mukesh-AmlPro/crypto-investigation-engine"
PRODUCTION = "https://amlpro-intelligence.up.railway.app"
ENDPOINTS = {
    "GitHub Actions": "/actions/runs?per_page=10",
    "Pull Requests": "/pulls?state=open&per_page=10",
    "Issues": "/issues?state=open&per_page=10",
    "Branches": "/branches?per_page=10",
    "Commits": "/commits?sha=main&per_page=10",
    "GitHub Project Board": "/actions/workflows/project-board-sync.yml/runs?event=schedule&branch=main&per_page=1",
}

# The board workflow runs once a day and GitHub often starts it late: stale means two runs were missed.
BOARD_STALE_AFTER = timedelta(hours=50)


def scheduled_project_observation(payload, now):
    runs = payload["workflow_runs"]
    if not runs:
        return "Unverified · no scheduled run returned", []
    item = runs[0]
    created = datetime.fromisoformat(item["created_at"])
    outcome = item["conclusion"] or item["status"]
    label = "Stale" if now - created > BOARD_STALE_AFTER else "Observed"
    return f"{label} · scheduled workflow {outcome}", [{
        "label": "Latest scheduled Project 4 workflow",
        "detail": f"{outcome} · {created.isoformat()}",
        "url": f"{WEB}/actions/runs/{int(item['id'])}",
    }]


def observe(read=urlopen):
    token = os.environ.get("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "AMLPro-Progress"}
    result = {}
    rate_limited = False
    for name, path in ENDPOINTS.items():
        if rate_limited:
            result[name] = {"status": "Unavailable · GitHub rate limit reached", "records": []}
            continue
        try:
            request = Request(API + path, headers=headers)
            if token:
                request.add_unredirected_header("Authorization", "Bearer " + token)
            with read(request, timeout=5) as response:
                payload = json.load(response)
            observed = datetime.now(timezone.utc)
            status = "Observed · recent results"
            if name == "GitHub Project Board":
                status, records = scheduled_project_observation(payload, observed)
            elif name == "GitHub Actions":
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
            result[name] = {"status": status, "records": records, "observed_at": observed.isoformat()}
        except HTTPError as exc:
            result[name] = {"status": f"Unavailable · HTTP {exc.code}", "records": []}
            rate_limited = exc.code == 429 or (exc.code == 403 and exc.headers and (
                exc.headers.get("x-ratelimit-remaining") == "0" or exc.headers.get("retry-after") is not None
            ))
            exc.close()
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, IndexError):
            result[name] = {"status": "Unavailable · source read failed", "records": []}
    result["Live website and deployment health"] = observe_production(read)
    return result


def observe_production(read=urlopen):
    checks = (("Public website", "/", None), ("Health", "/health", "healthy"),
              ("Readiness", "/ready", "ready"))
    records = []
    for label, path, expected in checks:
        target = PRODUCTION + path
        outcome = "Unavailable · source read failed"
        try:
            request = Request(target, headers={"User-Agent": "AMLPro-Progress",
                                               "Accept": "application/json" if expected else "text/html"})
            with read(request, timeout=5) as response:
                if response.geturl() != target:
                    outcome = "Unverified · redirected"
                else:
                    body = response.read(65536)
                    matched = json.loads(body).get("status") == expected if expected else HOME_MARKER in body
                    outcome = "Observed · passed" if matched else "Unverified · unexpected response"
        except HTTPError as exc:
            outcome = f"Observed · HTTP {exc.code}"
        except (URLError, TimeoutError, ValueError, TypeError, AttributeError):
            pass
        records.append({"label": label, "detail": outcome, "url": target})
    passed = sum(record["detail"] == "Observed · passed" for record in records)
    return {"status": f"{passed}/{len(checks)} public probes verified · deployment metadata unverified",
            "records": records, "observed_at": datetime.now(timezone.utc).isoformat()}
