"""Generate the feature-level visual transformation tracker for S12.21 (owner order 2026-12-19 12:07).

Source of truth for features: docs/roadmap/roadmap.json sections S3-S10 (the eight AMLPro tools: Trace, Explorer, DeFi,
Monitor, Risk, Cases, Assistant, OSINT), every item and subtask, existing or planned. Each row gets the tool, the
workspace and sub-tab it belongs in, its functional status, the visualisation it needs, its interactive controls,
its backend data source, its visual completion and its acceptance criteria. Visual progress lives in
docs/roadmap/ui_visual_progress.json (feature id -> percent and evidence) so regenerating never loses it.

Run:  python3 scripts/ui_feature_matrix.py          (writes docs/roadmap/UI_FEATURE_MATRIX.md and ui_feature_matrix.json)
      python3 scripts/ui_feature_matrix.py --check  (fails if the files are out of date)
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROADMAP = ROOT / "docs/roadmap/roadmap.json"
PROGRESS = ROOT / "docs/roadmap/ui_visual_progress.json"
OUT_JSON = ROOT / "docs/roadmap/ui_feature_matrix.json"
OUT_MD = ROOT / "docs/roadmap/UI_FEATURE_MATRIX.md"

# Owner design references (docs/design/references, received 2026-12-19) per tool section.
REFERENCES = {"S3": "03-trace.jpg", "S4": "04-explorer.jpg", "S5": "05-defi.jpg", "S6": "06-monitor.jpg", "S7": "07-risk.jpg",
              "S8": "08-cases.jpg", "S9": "09-assistant.jpg", "S10": "10-osint.jpg"}

TOOLS = {"S3": ("AMLPro Trace", "#flow"), "S4": ("AMLPro Explorer", "#wallet"), "S5": ("AMLPro DeFi", "#safe"),
         "S6": ("AMLPro Monitor", "#watchlist"), "S7": ("AMLPro Risk", "#screen"), "S8": ("AMLPro Cases", "#cases"),
         "S9": ("AMLPro Assistant", "#wallet"), "S10": ("AMLPro OSINT", "#osint")}

# Workspace sub-tabs per tool: (sub-tab, keywords). First match wins; the last entry is the default.
SUBTABS = {
    "S3": [("Fund flow canvas", r"canvas|graph|node|edge|layout|annotat"), ("Auto trace", r"trace|hop|path|dead.?end|exposure|attribution|fifo|lifo|taint|haircut"),
           ("Cross-chain", r"cross|bridge|swap|chain hop"), ("Pursuit", r"pursuit|stolen|recover|freez"),
           ("History download", r"history|export|download|csv"), ("Trace workspace", r".")],
    "S4": [("Wallet overview", r"wallet|address|balance|profile|first funder|exchange endpoint"), ("Transactions", r"transaction|tx|fee|replace|mempool|compare|search"),
           ("Tokens", r"token|nft|erc|asset|contract"), ("Explorer utilities", r".")],
    "S5": [("Protocol activity", r"swap|pool|liquid|dex|amm|protocol|defi"), ("Mixers and privacy", r"mixer|privacy|coinjoin|tornado"),
           ("Safe multisig", r"safe|multisig|owner|signer"), ("DeFi workspace", r".")],
    "S6": [("Alerts", r"alert|triage|notif|webhook|deliver"), ("Watchlist", r"watch|monitor|wallet|address"),
           ("Rules", r"rule|threshold|policy|schedule"), ("KYT", r"kyt|deposit|withdraw|customer"), ("Monitor workspace", r".")],
    "S7": [("Screening", r"screen|batch|sanction"), ("Exposure", r"exposure|propagat|source of funds|use of funds"),
           ("Risk models", r"model|score|awrm|atrm|calibrat|weight"), ("Labels and entities", r"label|entity|attribution|cluster"),
           ("Policies", r"policy|jurisdiction|threshold|tier"), ("Typologies", r"typolog|pattern|poison|imperson|behaviour|dna"), ("Risk workspace", r".")],
    "S8": [("Case board", r"case|kanban|task|deadline|assign"), ("Evidence", r"evidence|manifest|chain of custody|redact|upload"),
           ("Reports", r"report|str|sar|narrative|export|pdf"), ("Customers", r"customer|client|kyc"), ("Collaboration", r"member|comment|share|review"),
           ("Cases workspace", r".")],
    "S9": [("Assistant", r"assistant|llm|copilot|explain|summary|narrative|ask"), ("Quality review", r"review|quality|check"), ("Assistant workspace", r".")],
    "S10": [("Domains", r"domain|dns|whois|rdap|certificate|site"), ("Scam intelligence", r"scam|fraud|imperson|victim|recovery"),
            ("Indicators and sharing", r"ioc|stix|share|indicator|threat"), ("Entities", r"entity|attribution|link"), ("OSINT workspace", r".")],
}

# Visualisation rules: (keywords, visualisation, controls, data source hint). All matching rules apply (max 3).
VIS = [
    (r"flow|trace|path|hop|bridge|cross", "Sankey of value by hop and interactive relationship graph", "hop depth slider, direction toggle, asset filter, node drill-down", "/api/v1/intel/trace"),
    (r"exposure|source of funds|use of funds|categor", "Stacked bar by category with denominators; 30/90/365-day trend", "direction toggle, asset selector, window selector", "/api/v1/intel/wallet (exposure_breakdown)"),
    (r"history|timeline|activity|time|recency|deadline", "Timeline with zoom and brushing; activity heatmap (hour x weekday)", "date range brush, granularity switch", "/api/v1/intel/wallet (transfers, behaviour_profile)"),
    (r"counterpart|entity|cluster|group|relationship|attribution|link", "Relationship map with entity grouping", "group by entity, expand node, filter by label", "/api/v1/intel/dossier, /api/v1/workspace/entity-groups"),
    (r"sanction|screen|batch", "Screening result cards with match-type badges; list freshness gauge", "list filter, match type filter", "/api/v1/screening, /api/v1/admin/central-intel/sanctions"),
    (r"risk|score|model|weight|calibrat", "Score gauge with contribution waterfall", "factor expand, model version selector", "/api/v1/intel/wallet (risk), /api/v1/risk-models"),
    (r"alert|monitor|watch|triage|kyt", "Alert funnel and severity heatmap; per-wallet activity sparkline", "severity filter, status tabs, bulk actions", "/api/v1/monitoring/alerts"),
    (r"case|task|kanban|evidence|report|customer", "Case kanban, deadline timeline, evidence graph", "drag between columns, filter by assignee, drill into evidence", "/api/v1/cases"),
    (r"token|asset|balance|nft|contract|swap|pool|defi|protocol", "Asset composition donut and protocol interaction bars", "asset filter, protocol drill-down", "/api/v1/intel/wallet (defi, balances)"),
    (r"domain|dns|osint|website|scam|phish", "Domain change timeline and infrastructure map", "event filter, snapshot compare", "/api/v1/osint"),
    (r"label|confidence|source|dataset", "Source provenance chips with confidence meter", "source filter, confidence filter", "/api/v1/intel/central"),
    (r"assistant|llm|summary|narrative|copilot", "Structured findings panel with evidence links", "regenerate, accept/reject finding", "/api/v1/cases/{id}/copilot-plan"),
]
DEFAULT_VIS = ("KPI cards and an advanced table (sort, filter, column chooser, sticky header)", "search, column filters, pagination", "tool API")

STATUS_BASE = {"CODE COMPLETE": 25, "COMPLETE": 25, "DONE": 25, "IN PROGRESS": 10, "NOT STARTED": 0, "BLOCKED": 0}


def _subtab(sec, title):
    t = title.lower()
    for name, pat in SUBTABS[sec]:
        if re.search(pat, t):
            return name
    return SUBTABS[sec][-1][0]


def _vis(title, evidence):
    t = (title + " " + (evidence or "")[:400]).lower()
    hits = [v for v in VIS if re.search(v[0], title.lower())] or [v for v in VIS if re.search(v[0], t)]
    if not hits:
        return [DEFAULT_VIS]
    return [(v[1], v[2], v[3]) for v in hits[:3]]


def _api_from_evidence(ev):
    found = sorted(set(re.findall(r"(?:GET|POST|PUT|DELETE)?\s*(/api/v1/[A-Za-z0-9_\-/{}.]+)", ev or "")))
    return found[:4]


def build():
    road = json.loads(ROADMAP.read_text(encoding="utf-8"))
    progress = json.loads(PROGRESS.read_text(encoding="utf-8")) if PROGRESS.exists() else {}
    rows = []
    for sec in road["sections"]:
        if sec["id"] not in TOOLS:
            continue
        tool, route = TOOLS[sec["id"]]
        for item in sec["items"]:
            entries = [(item, None)] + [(st, item) for st in item.get("subtasks", [])]
            for f, parent in entries:
                status = f.get("status", "NOT STARTED")
                vis = _vis(f["title"], f.get("evidence"))
                apis = _api_from_evidence(f.get("evidence")) or [v[2] for v in vis]
                applicable = status not in ("NOT APPLICABLE",)
                p = progress.get(f["id"], {})
                rows.append({
                    "id": f["id"], "parent": parent["id"] if parent else None, "tool": tool, "route": route,
                    "sub_tab": _subtab(sec["id"], f["title"] + " " + (parent["title"] if parent else "")),
                    "feature": f["title"], "kind": "existing" if status in ("CODE COMPLETE", "COMPLETE", "DONE", "IN PROGRESS") else "planned",
                    "functional_status": status, "visualisation": "; ".join(v[0] for v in vis),
                    "controls": "; ".join(v[1] for v in vis), "data_source": ", ".join(apis),
                    "visual_completion_pct": p.get("pct", 0), "visual_evidence": p.get("evidence", ""),
                    "applicable": applicable,
                    "design_reference": "docs/design/references/" + REFERENCES[sec["id"]],
                    "functional_acceptance": ("Works against production data; existing behaviour, permissions and plan limits unchanged; "
                                              "automated tests pass" if status != "NOT STARTED" else
                                              "Feature built and tested first (functional work tracked in its roadmap item)"),
                    "visual_acceptance": ("Black, gold and charcoal tokens; real data only (no placeholder figures); empty, loading and error states; "
                                          "keyboard reachable with visible focus; WCAG AA contrast; usable at 360 px and 1440 px; "
                                          "Chrome screenshot reviewed against the tool's design reference page (same or better quality) and stored as evidence"),
                })
    return rows


def render_md(rows):
    tools = {}
    for r in rows:
        tools.setdefault(r["tool"], []).append(r)
    out = ["# AMLPro feature-level visual transformation tracker (S12.21)", "",
           "Generated by `scripts/ui_feature_matrix.py` from `docs/roadmap/roadmap.json` (sections S3-S10, every item and subtask) "
           "and `docs/roadmap/ui_visual_progress.json`. Do not edit by hand; update the roadmap or the progress file and regenerate.", "",
           "A feature counts as visually complete only at 100%, after functional tests pass and a Chrome screenshot of production is "
           "reviewed against the tool's page in `docs/design/references/` (see `docs/design/README.md`).", "", "## Summary", "",
           "| Tool | Features | Existing | Planned | Visual average | Visually complete |", "|---|---|---|---|---|---|"]
    for tool, rs in tools.items():
        avg = round(sum(r["visual_completion_pct"] for r in rs) / len(rs), 1)
        out.append(f"| {tool} | {len(rs)} | {sum(r['kind'] == 'existing' for r in rs)} | {sum(r['kind'] == 'planned' for r in rs)} | "
                   f"{avg}% | {sum(r['visual_completion_pct'] >= 100 for r in rs)} |")
    out += ["", "Shared acceptance criteria:", "",
            f"- Functional: {rows[0]['functional_acceptance'] if rows else ''}", f"- Visual: {rows[0]['visual_acceptance'] if rows else ''}", ""]
    for tool, rs in tools.items():
        out += [f"## {tool}", "", f"Design reference: `{rs[0]['design_reference']}`", "", "| ID | Sub-tab | Feature | Status | Visualisation | Controls | Data source | Visual % |",
                "|---|---|---|---|---|---|---|---|"]
        for r in sorted(rs, key=lambda r: (r["sub_tab"], r["id"])):
            esc = lambda s: str(s).replace("|", "/").replace("\n", " ")
            out.append(f"| {r['id']} | {esc(r['sub_tab'])} | {esc(r['feature'])} | {r['functional_status']} | {esc(r['visualisation'])} | "
                       f"{esc(r['controls'])} | {esc(r['data_source'])} | {r['visual_completion_pct']}% |")
        out.append("")
    return "\n".join(out) + "\n"


def main(argv):
    rows = build()
    js = json.dumps({"generated_from": "docs/roadmap/roadmap.json S3-S10", "rows": rows}, indent=2, ensure_ascii=False) + "\n"
    md = render_md(rows)
    if "--check" in argv:
        ok = OUT_JSON.exists() and OUT_JSON.read_text(encoding="utf-8") == js and OUT_MD.read_text(encoding="utf-8") == md
        print("ui feature matrix up to date" if ok else "ui feature matrix is stale: run python3 scripts/ui_feature_matrix.py")
        return 0 if ok else 1
    OUT_JSON.write_text(js, encoding="utf-8")
    OUT_MD.write_text(md, encoding="utf-8")
    print(f"{len(rows)} features written")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
