"""Private views of the locally published AMLPro development register."""
from html import escape
import json
import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

from app.auth import require_roles
from app.roles import SUPER_ADMIN

router = APIRouter(prefix="/api/v1/admin/development-progress", tags=["Development progress"])
admin = Depends(require_roles(SUPER_ADMIN))
HEADERS = {"Cache-Control": "no-store"}
REPO = "https://github.com/mukesh-AmlPro/crypto-investigation-engine/"
PUBLIC_HEALTH = {"https://amlpro-intelligence.up.railway.app" + path for path in ("/", "/health", "/ready")}
COLORS = {"Done": "done", "Blocked": "blocked", "In Progress": "active", "QA Testing": "active", "In Review": "active"}


def read_report():
    path = os.getenv("AMLPRO_DEVELOPMENT_PROGRESS_PATH")
    if not path:
        raise HTTPException(503, "A development progress snapshot is not configured.")
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data["schema_version"] != 1:
            raise ValueError("Unsupported schema")
        return data
    except (OSError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "Development progress snapshot is unavailable.") from None


@router.get("")
def progress(_user=admin):
    return JSONResponse(read_report(), headers=HEADERS)


def links(urls):
    return " ".join(f'<a href="{escape(url)}">{escape(url.removeprefix(REPO))}</a>'
                    for url in urls if url.startswith(REPO) or url in PUBLIC_HEALTH)


def render(report):
    def groups(items):
        for entry in items:
            counts = " · ".join(f"{entry[k]} {k.replace('_', ' ')}"
                                for k in ("total", "completed", "pending", "in_progress", "blocked"))
            percentages = " · ".join(f"{k} {v}%" for k, v in entry["percent"].items())
            activity = f"Current: {', '.join(entry['current']) or 'Unavailable'} · Next: {entry['next'] or 'Unavailable'}"
            rows = []
            for identifier in entry["task_ids"]:
                task = report["tasks"][identifier]
                state = task["state"]
                rows.append(f'<li><strong>{escape(identifier)} {escape(task["title"])}</strong> '
                            f'<span class="{COLORS.get(state, "pending")}">{escape(state)}</span>'
                            f'<p>{escape(task["acceptance_criteria"])}</p><p>{links(task["evidence"])}</p></li>')
            yield (f'<details><summary>{escape(entry["name"])} · {escape(counts)}</summary>'
                   f'<p>{escape(percentages)}</p><p>{escape(activity)} · {escape(entry["updated_at"])}</p>'
                   f'<ul>{"".join(rows)}</ul></details>')
    sections = []
    for item in report["sections"]:
        rows = "".join(f'<li>{escape(record["label"])} · {escape(record["detail"])} · {links([record["url"]])}</li>'
                       for record in item.get("records", []))
        observed = item.get("observed_at", "")
        confirmed = item.get("confirmed")
        verified = (f'<p>{escape(confirmed["status"])} · {escape(confirmed["at"])} · {links(confirmed["links"])}</p>'
                    if confirmed else "")
        sections.append(f'<details><summary>{escape(item["name"])} · {escape(item["status"])}</summary>'
                        f'<p>{escape(observed)}</p>{verified}<ul>{rows}</ul><p>{links(item["links"])}</p></details>')
    current = ", ".join(report["current"]) or "No active slice recorded"
    candidate = report["next"]
    following = candidate["id"] if candidate else report["selection_status"]
    history = "".join(f'<li>{escape(item["at"])} · {escape(item["status"])} · {escape(item["slice"] or "—")}</li>'
                      for item in report.get("history", []))
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>AMLPro Development Progress</title><style>'
        'body{background:#101622;color:#e5eef9;font:1rem system-ui;margin:auto;padding:1.5rem;max-width:75rem}'
        'details{border:1px solid #475569;padding:.8rem;margin:.5rem 0;border-radius:.5rem}summary{cursor:pointer}'
        'a,.active{color:#93c5fd}.done{color:#86efac}.pending{color:#fda4af}.blocked{color:#fcd34d}'
        'li p{margin:.4rem 0;overflow-wrap:anywhere}</style>'
        '<main><h1>AMLPro Development Progress</h1>'
        f'<p>Updated {escape(report["updated_at"])} · <a href="/api/v1/admin/development-progress/view">Refresh</a></p>'
        f'<p>Current work: {escape(current)} · Next eligible: {escape(following)}</p>'
        f'<h2>Monitoring</h2>{"".join(sections)}<h2>Execution history</h2>'
        f'{f"<ol>{history}</ol>" if history else "<p>No watchdog observations recorded.</p>"}'
        f'<h2>Milestones</h2>{"".join(groups(report["milestones"]))}'
        f'<h2>Product modules</h2>{"".join(groups(report["modules"]))}</main></html>'
    )


@router.get("/view", response_class=HTMLResponse)
def progress_view(_user=admin):
    try:
        page = render(read_report())
    except (KeyError, TypeError, AttributeError):
        raise HTTPException(503, "Development progress snapshot is invalid.") from None
    return HTMLResponse(page, headers={**HEADERS, "Refresh": "300"})
