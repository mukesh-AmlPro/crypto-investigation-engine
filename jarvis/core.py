"""AMLPro JARVIS core: a local, read-only status assistant for the owner's PC (roadmap J01–J04, J06).

What it does now: reports AMLPro roadmap progress, this repository's git state, GitHub pull requests and CI on
main, production health, and the PC's CPU/RAM/disk. It acts only through jarvis/actions.py: fixed actions, each run only after the owner's yes (J08).

Security (docs/roadmap/JARVIS_PLAN.md):
* Listens on 127.0.0.1 only; refuses to start on any other address.
* Every request needs the local access token, sent as the X-Jarvis-Token header (the token is created on first
  run and stored in the user's profile with owner-only permissions; it is never logged).
* The Host header must be 127.0.0.1 or localhost with the configured port, which blocks DNS-rebinding pages.
* Outbound requests go only to api.github.com, the AMLPro production URL and, only if the owner turns on phone
  approvals (jarvis/remote.py), api.telegram.org; a GitHub token is optional (the
  repository is public), read from the JARVIS_GITHUB_TOKEN environment variable, and is never logged or shown.
* Anything that cannot be read is reported as UNKNOWN or STALE, never guessed.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import httpx

REPO = os.getenv("JARVIS_REPO", "mukesh-AmlPro/crypto-investigation-engine")
PRODUCTION = os.getenv("JARVIS_PRODUCTION_URL", "https://amlpro-intelligence.up.railway.app")
HOST = "127.0.0.1"
PORT = int(os.getenv("JARVIS_PORT", "8765"))
ROOT = Path(__file__).resolve().parents[1]
SECRET_PATTERNS = [re.compile(p) for p in (r"gh[pousr]_[A-Za-z0-9]{20,}", r"github_pat_[A-Za-z0-9_]{20,}", r"xkeysib-[A-Za-z0-9-]{20,}", r"\d{6,12}:[A-Za-z0-9_-]{30,}",
                                              r"(?i)(password|secret|token|api[_-]?key)\s*[=:]\s*\S+")]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def redact(text: str) -> str:
    for p in SECRET_PATTERNS:
        text = p.sub("[redacted]", text)
    return text


# ------------------------------------------------------------------ local access token

def token_path() -> Path:
    base = Path(os.getenv("JARVIS_HOME") or (Path(os.getenv("APPDATA") or Path.home()) / "AMLProJarvis"))
    return base / "access-token"


def access_token() -> str:
    path = token_path()
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    value = secrets.token_urlsafe(32)
    path.write_text(value, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:  # Windows: the file lives in the user's own profile folder
        pass
    return value


def token_ok(given: str | None) -> bool:
    return bool(given) and hmac.compare_digest(given, access_token())


def host_ok(host_header: str | None, port: int = PORT) -> bool:
    return (host_header or "").lower() in (f"127.0.0.1:{port}", f"localhost:{port}")


# ------------------------------------------------------------------ status sources

def roadmap_status() -> dict:
    path = ROOT / "docs" / "roadmap" / "roadmap.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        w = data["status_weights"]
        sections = []
        all_items = []
        for s in data["sections"]:
            items = s["items"]
            all_items += items
            sections.append({"id": s["id"], "name": s["name"], "percent": round(sum(w[i["status"]] for i in items) / len(items)),
                             "blocked": [i["id"] for i in items if i["status"] == "BLOCKED"]})
        return {"status": "ok", "updated": data["updated"], "overall": round(sum(w[i["status"]] for i in all_items) / len(all_items)),
                "sections": sections, "waiting_on_owner": [f"{i['id']} {i['title']}" for i in all_items if i["status"] == "BLOCKED"]}
    except (OSError, ValueError, KeyError, ZeroDivisionError) as exc:
        return {"status": "unknown", "error": type(exc).__name__}


GIT_COMMANDS = {  # allowlist: fixed read-only commands, no user input
    "branch": ["git", "rev-parse", "--abbrev-ref", "HEAD"],
    "head": ["git", "log", "-1", "--format=%h %s (%cr)"],
    "changes": ["git", "status", "--porcelain"],
}


def git_status(runner=subprocess.run) -> dict:
    out = {}
    try:
        for key, cmd in GIT_COMMANDS.items():
            r = runner(cmd, cwd=ROOT, capture_output=True, text=True, timeout=10, check=False)
            if r.returncode != 0:
                return {"status": "unknown", "error": f"git {key} failed"}
            out[key] = r.stdout.strip()
        changed = [line for line in out["changes"].splitlines() if line.strip()]
        return {"status": "ok", "branch": out["branch"], "last_commit": redact(out["head"]), "uncommitted_files": len(changed)}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"status": "unknown", "error": type(exc).__name__}


def github_status(client: httpx.Client) -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "AMLPro-JARVIS"}
    tok = os.getenv("JARVIS_GITHUB_TOKEN", "").strip()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    try:
        prs = client.get(f"https://api.github.com/repos/{REPO}/pulls", params={"state": "open", "per_page": 20}, headers=headers)
        prs.raise_for_status()
        sha = client.get(f"https://api.github.com/repos/{REPO}/commits/main", headers=headers)
        sha.raise_for_status()
        head = sha.json()
        runs = client.get(f"https://api.github.com/repos/{REPO}/commits/{head['sha']}/check-runs", params={"per_page": 100}, headers=headers)
        runs.raise_for_status()
        conclusions = [r.get("conclusion") or r.get("status") for r in runs.json().get("check_runs", [])]
        return {"status": "ok", "open_pull_requests": [{"number": p["number"], "title": redact(p["title"])[:120],
                                                        "author": p["user"]["login"]} for p in prs.json()],
                "main": {"commit": head["sha"][:7], "message": redact(head["commit"]["message"].splitlines()[0])[:120],
                         "checks": {c: conclusions.count(c) for c in sorted(set(conclusions))}}}
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        return {"status": "unknown", "error": type(exc).__name__}


def production_status(client: httpx.Client) -> dict:
    try:
        r = client.get(f"{PRODUCTION}/health")
        return {"status": "ok" if r.status_code == 200 else "degraded", "http": r.status_code}
    except httpx.HTTPError as exc:
        return {"status": "unknown", "error": type(exc).__name__}


def pc_status() -> dict:
    try:
        import psutil
        disk = psutil.disk_usage(str(Path.home().anchor or "/"))
        mem = psutil.virtual_memory()
        top = sorted(psutil.process_iter(["name", "memory_percent"]), key=lambda p: p.info.get("memory_percent") or 0, reverse=True)[:5]
        return {"status": "ok", "cpu_percent": psutil.cpu_percent(interval=0.3), "memory_percent": mem.percent,
                "memory_total_gb": round(mem.total / 2 ** 30, 1), "disk_free_gb": round(disk.free / 2 ** 30, 1),
                "top_memory": [{"name": p.info.get("name"), "memory_percent": round(p.info.get("memory_percent") or 0, 1)} for p in top]}
    except Exception as exc:  # psutil missing or access denied: report, do not guess
        return {"status": "unknown", "error": type(exc).__name__}


def next_action() -> str:
    try:
        text = (ROOT / "NEXT_ACTION.md").read_text(encoding="utf-8")
        steps = [line for line in text.splitlines() if re.match(r"^\d+\.", line.strip())]
        return redact(re.sub(r"\*\*|`", "", steps[0].strip()))[:300] if steps else "UNKNOWN"
    except OSError:
        return "UNKNOWN"


def full_status(client: httpx.Client | None = None) -> dict:
    own = client is None
    client = client or httpx.Client(timeout=10, follow_redirects=False)
    try:
        return {"generated_at": now(), "roadmap": roadmap_status(), "repository": git_status(), "github": github_status(client),
                "production": production_status(client), "pc": pc_status(), "next_action": next_action()}
    finally:
        if own:
            client.close()


def spoken_summary(s: dict) -> str:
    """Short text for the status card and, later, text-to-speech (J05)."""
    parts = []
    r = s.get("roadmap", {})
    parts.append(f"AMLPro is {r['overall']} percent complete." if r.get("status") == "ok" else "Roadmap status is unknown.")
    g = s.get("github", {})
    if g.get("status") == "ok":
        checks = g["main"]["checks"]
        failed = checks.get("failure", 0)
        parts.append(f"{len(g['open_pull_requests'])} open pull requests. Main has {failed} failing check{'s' if failed != 1 else ''}.")
    else:
        parts.append("GitHub status is unknown.")
    p = s.get("production", {})
    parts.append("Production is healthy." if p.get("status") == "ok" else f"Production is {p.get('status', 'unknown')}.")
    waiting = r.get("waiting_on_owner") or []
    if waiting:
        parts.append(f"{len(waiting)} item{'s' if len(waiting) != 1 else ''} wait for you.")
    return " ".join(parts)
