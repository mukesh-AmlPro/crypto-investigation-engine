"""The case report as one HTML file that can be searched and sorted without AMLPro or the internet (roadmap S8.9.01).

The same report as the PDF and JSON, nothing added. The page loads nothing from anywhere: its policy allows only the style and the one script
that are part of it. Everything from a case is escaped. The signed forms stay the JSON and the PDF; this one names their content hash.
"""
import base64
import hashlib
import math
from html import escape
from urllib.parse import quote

from app.case_report import list_line, revision_rows
from app.intel.history_export import EXPLORER_TX
from app.redaction import redaction_rows

MAX_DRAWN = 40
STYLE = """
:root{color-scheme:light dark;--bg:#fbfaf7;--card:#fff;--text:#1d1a15;--muted:#5f584b;--line:#ddd6c8;--accent:#8a4b0f;--mark:#ffe39a}
@media(prefers-color-scheme:dark){:root{--bg:#14120e;--card:#1d1a15;--text:#f2ece0;--muted:#b9ae9a;--line:#3a3428;--accent:#f0b45c;--mark:#5c4710}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}
main,header{max-width:1100px;margin:0 auto;padding:16px}h1{font-size:24px;margin:8px 0}h2{font-size:18px;margin:0}h3{font-size:15px;margin:16px 0 6px}
#tools{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);z-index:2}#tools div{max-width:1100px;margin:0 auto;padding:10px 16px;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
input,button{font:inherit;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px;min-height:38px}#q{flex:1 1 240px}button{cursor:pointer}
details.s{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:14px 0;padding:12px 16px}summary{cursor:pointer}summary h2{display:inline}
.w{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;margin:8px 0}th,td{text-align:left;vertical-align:top;padding:7px 9px;border-bottom:1px solid var(--line);overflow-wrap:anywhere;min-width:90px}
th button{border:0;background:none;padding:2px 0;font-weight:600;min-height:28px}code{font:13px ui-monospace,Consolas,monospace;overflow-wrap:anywhere}h3,p{overflow-wrap:anywhere}a,.pick{color:var(--accent)}.pick{border:0;background:none;padding:0;min-height:0;text-align:left;text-decoration:underline dotted;overflow-wrap:anywhere}
.muted{color:var(--muted)}mark{background:var(--mark);color:inherit}svg{width:100%;min-width:720px;height:auto;max-height:560px}svg line{stroke:var(--muted);stroke-width:1}svg circle{fill:var(--accent)}svg text{font:12px ui-monospace,monospace;fill:var(--text)}svg .off{opacity:.12}svg g{cursor:pointer}
[hidden]{display:none!important}@media print{#tools{display:none}details.s{break-inside:avoid;border:0}}
"""
SCRIPT = """
(function(){'use strict';
var q=document.getElementById('q'),n=document.getElementById('n'),rows=[].slice.call(document.querySelectorAll('tbody:not(.head) tr, p.item'));
function run(){var t=q.value.trim().toLowerCase(),hit=0;
rows.forEach(function(r){var ok=!t||r.textContent.toLowerCase().indexOf(t)>-1;r.hidden=!ok;if(ok)hit++});
document.querySelectorAll('svg').forEach(function(s){var near={},some=false;
s.querySelectorAll('line').forEach(function(l){var on=t&&(l.dataset.a.toLowerCase().indexOf(t)>-1||l.dataset.b.toLowerCase().indexOf(t)>-1);if(on){near[l.dataset.a]=near[l.dataset.b]=some=true}});
s.querySelectorAll('g').forEach(function(g){if(t&&g.dataset.a.toLowerCase().indexOf(t)>-1){near[g.dataset.a]=some=true}});
s.querySelectorAll('g').forEach(function(g){g.classList.toggle('off',some&&!near[g.dataset.a])});
s.querySelectorAll('line').forEach(function(l){l.classList.toggle('off',some&&!(l.dataset.a.toLowerCase().indexOf(t)>-1||l.dataset.b.toLowerCase().indexOf(t)>-1))})});
if(t)document.querySelectorAll('details.s').forEach(function(d){if([].some.call(d.querySelectorAll('tbody:not(.head) tr, p.item'),function(r){return !r.hidden}))d.open=true});
n.textContent=t?hit+' of '+rows.length+' entries match':rows.length+' entries'}
q.addEventListener('input',run);
document.getElementById('clear').addEventListener('click',function(){q.value='';run();q.focus()});
document.getElementById('all').addEventListener('click',function(){var d=[].slice.call(document.querySelectorAll('details.s')),open=d.some(function(x){return !x.open});d.forEach(function(x){x.open=open})});
document.addEventListener('click',function(e){var p=e.target.closest('[data-pick]');if(p){q.value=p.dataset.pick;run();return}
var h=e.target.closest('th button');if(!h)return;var th=h.parentNode,b=th.closest('table').tBodies[0],i=th.cellIndex,down=th.getAttribute('aria-sort')==='ascending';
[].forEach.call(th.parentNode.children,function(x){x.removeAttribute('aria-sort')});th.setAttribute('aria-sort',down?'descending':'ascending');
[].slice.call(b.rows).sort(function(x,y){var a=x.cells[i].textContent.trim(),c=y.cells[i].textContent.trim(),num=/^-?[0-9]+([.][0-9]+)?$/;
var v=num.test(a)&&num.test(c)?a-c:a.localeCompare(c);return down?-v:v}).forEach(function(r){b.appendChild(r)})});
document.addEventListener('keydown',function(e){if((e.key==='Enter'||e.key===' ')&&e.target.matches('svg g')){e.preventDefault();q.value=e.target.dataset.pick;run()}});
run()})();
"""


def _e(value) -> str:
    return escape("—" if value in (None, "") else str(value), quote=True)


def _pick(value) -> str:
    return f'<button type="button" class="pick" data-pick="{_e(value)}"><code>{_e(value)}</code></button>' if value else "—"


def _tx(network, tx) -> str:
    url = EXPLORER_TX.get(network or "")
    link = f' <a href="{_e(url.replace("{}", quote(str(tx), safe="")))}" target="_blank" rel="noopener noreferrer">explorer</a>' if url and tx else ""
    return _pick(tx) + link


def _table(head: list[str], rows: list[list[str]], none: str) -> str:
    """Cells are HTML that was already escaped."""
    if not rows:
        return f'<p class="muted">{_e(none)}</p>'
    return ('<div class="w"><table><thead><tr>' + "".join(f'<th scope="col"><button type="button">{_e(h)}</button></th>' for h in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows) + "</tbody></table></div>")


def _section(title: str, body: str, is_open: bool = True) -> str:
    return f'<details class="s"{" open" if is_open else ""}><summary><h2>{_e(title)}</h2></summary>{body}</details>'


def _graph(nodes: list, edges: list) -> str:
    nodes = [a for a in nodes if a][:MAX_DRAWN]
    if len(nodes) < 2:
        return ""
    place = {a: (450 + 330 * math.cos(2 * math.pi * i / len(nodes)), 230 + 190 * math.sin(2 * math.pi * i / len(nodes))) for i, a in enumerate(nodes)}
    lines = list(dict.fromkeys((e["from"], e["to"]) for e in edges if e["from"] in place and e["to"] in place and e["from"] != e["to"]))
    draw = "".join(f'<line data-a="{_e(a)}" data-b="{_e(b)}" x1="{place[a][0]:.1f}" y1="{place[a][1]:.1f}" x2="{place[b][0]:.1f}" y2="{place[b][1]:.1f}"/>' for a, b in lines)
    draw += "".join(f'<g tabindex="0" role="button" aria-label="Show {_e(a)}" data-a="{_e(a)}" data-pick="{_e(a)}"><circle cx="{x:.1f}" cy="{y:.1f}" r="7"/>'
                    f'<text x="{x:.1f}" y="{y - 11:.1f}" text-anchor="middle">{_e(str(a)[:6] + "…" + str(a)[-4:])}</text></g>' for a, (x, y) in place.items())
    return f'<div class="w"><svg viewBox="0 0 900 460" role="group" aria-label="Addresses and transfers">{draw}</svg></div><p class="muted">Select an address to see only its entries. A line can stand for several transfers.</p>'


def _investigation(inv: dict) -> str:
    if inv.get("missing"):
        return f'<p class="item">Saved investigation {_e(inv["id"])} was deleted after it was linked.</p>'
    nodes, edges = inv["graph"]["nodes"], inv["graph"]["edges"]
    out = f'<h3>{_e(inv["title"])} · {_e(inv["network"])}</h3><p class="muted">{_e(inv["id"])}, saved {_e(inv["saved_at"])}, snapshot SHA-256 <code>{_e(inv["snapshot_sha256"])}</code></p>'
    if inv["trace_summary"]:
        out += "<p>" + _e(", ".join(f"{k}: {v}" for k, v in inv["trace_summary"].items() if not isinstance(v, (list, dict)))) + "</p>"
    out += _graph(nodes, edges)
    if len(nodes) > MAX_DRAWN:
        out += f'<p class="muted">The first {MAX_DRAWN} of {len(nodes)} addresses are drawn. The table below has every transfer that the report holds.</p>'
    out += _table(["From", "To", "Asset", "Amount", "Transaction"], [[_pick(e["from"]), _pick(e["to"]), _e(e["asset"]), _e(e["amount"]), _tx(inv["network"], e["tx_hash"])] for e in edges],
                  "No transfers in this snapshot.")
    if inv["exposures"]:
        out += _table(["Address", "Exposure", "Hop", "Reason"], [[_pick(x.get("address")), _e(x.get("exposure")), _e(x.get("hop")), _e(x.get("sanctions"))] for x in inv["exposures"] if isinstance(x, dict)], "")
    if inv.get("destinations"):
        out += "<h3>Where the funds went (labelled destinations, not taint-adjusted)</h3>" + _table(
            ["Category", "Entity", "Received (share of first-hop amount)", "Deposit addresses"], [[_e(d["category"]), _e(d["entity"]), _e(d["received"]), _e(d["addresses"])] for d in inv["destinations"]], "")
    return out


def report_html(r: dict) -> bytes:
    c, d = r["case"], r["final_decision"]
    signature = r.get("signature") or {}
    head = [["Report ID", _e(r["report_id"])], ["Case", f'{_e(c["title"])} ({_e(c["id"])})'], ["Status / priority", f'{_e(c["status"])} / {_e(c["priority"])}'],
            ["Case opened", _e(c["created_at"])], ["Report generated (UTC)", f'{_e(r["generated_at"])} by {_e(r["generated_by"])}'], ["Investigator", _e(r["investigator"])],
            ["Subject wallet", f'{_pick(c["subject_address"])} {_e(c["network"])}'], ["Sanctions dataset retrieved", _e(r["sanctions_dataset"] or "none loaded")],
            ["Content SHA-256", f'<code>{_e(r["content_sha256"])}</code>'],
            ["Signature", f'The same content was signed with key {_e(signature["key_id"])}. Check the JSON or PDF of this report on the /verify-report page.'
             if signature.get("status") == "signed" else "Not signed; the content hash can be compared."]] + [[_e(a), _e(b)] for a, b in redaction_rows(r) + revision_rows(r.get("revision"))]
    parts = ['<section><div class="w"><table><tbody class="head">' + "".join(f'<tr><th scope="row">{a}</th><td>{b}</td></tr>' for a, b in head) + "</tbody></table></div>"
             + (f'<p>{_e(c["description"])}</p>' if c.get("description") else "") + "</section>"]
    if es := r.get("executive_summary"):
        parts.append(_section("Summary by the investigator", "".join(f"<p>{_e(line)}</p>" for line in es["text"].split("\n") if line.strip())
                              + f'<p class="muted">Written by {_e(es["written_by"])} at {_e(es["written_at"])} (version {_e(es["version"])}). The sections below list the records.</p>'))
    parts.append(_section("Final analyst decision", _table(["Decision", "Rationale", "By", "When"], [[_e(d["decision"] or "Not recorded"), _e(d["rationale"]), _e(d["by"]), _e(d["at"])]], "")))
    parts.append(_section(f'Wallets ({len(r["wallets"])})', f'<p>{_e(list_line(r.get("sanctions_list")))}</p>' + _table(
        ["Network", "Address", "Sanctions", "Labels (classification · source)"],
        [[_e(w["network"]), _pick(w["address"]), _e(w["sanctions"] + (f" ({', '.join(w['sanctions_matches'])})" if w["sanctions_matches"] else "")),
          _e("; ".join(f"{x['label']} ({x['classification']} · {x['source']})" for x in w["labels"]))] for w in r["wallets"]], "No wallets linked.")))
    parts.append(_section(f'Transactions ({len(r["transactions"])})', _table(["Network", "Transaction", "Note"], [[_e(t["network"]), _tx(t["network"], t["tx_hash"]), _e(t["note"])] for t in r["transactions"]],
                                                                            "No transactions linked.")))
    parts.append(_section(f'Fund flows ({len(r["investigations"])})', "".join(_investigation(i) for i in r["investigations"]) or '<p class="muted">No saved investigations linked.</p>'))
    parts.append(_section("Findings, kept apart by type", "".join(f"<h3>{_e(kind)}</h3>" + _table(["When", "By", "Text"], [[_e(i["at"]), _e(i["by"]), _e(i["text"])] for i in items], "None recorded.")
                                                                  for kind, items in r["findings"].items())))
    runs = r.get("assistant_reviews") or []
    parts.append(_section("Assistant findings reviewed by an analyst", _table(
        ["Run", "Finding", "Evidence IDs", "Analyst review", "Reason"],
        [[_e(f'{run["run_id"]} · {run["run_at"][:16]}'), _e(f["title"]), _e(", ".join(f["evidence_ids"])), _e(f["review"] + (f' ({f["reviewed_by"]})' if f["reviewed_by"] else "")), _e(f["reason"])]
         for run in runs for f in run["findings"]], "The assistant recorded no finding in this case." if runs else "The investigation assistant was not run inside this case."), False))
    parts.append(_section(f'Evidence ({len(r["evidence_references"]) + len(r["evidence_files"])})', _table(
        ["Type", "Label", "Reference", "Added by", "When"], [[_e(x["type"]), _e(x["label"]), _e(x["reference"]), _e(x["added_by"]), _e(x["at"])] for x in r["evidence_references"]], "No evidence references.")
        + _table(["File", "SHA-256", "Uploaded by", "When", "Legal hold"], [[_e(f["name"]), f'<code>{_e(f["sha256"])}</code>', _e(f["uploaded_by"]), _e(f["at"]), "yes" if f["legal_hold"] else "no"]
                                                                          for f in r["evidence_files"]], "No evidence files.")))
    parts.append(_section("Decision history and reviewer sign-off", _table(
        ["When", "Decision", "Rationale", "Analyst", "Review"],
        [[_e(x["created_at"]), _e(x["decision"]), _e(x["rationale"]), _e(x["actor_email"]),
          _e(" · ".join(str(v) for v in ((x.get("review") or {}).get("outcome", x["review_status"]), (x.get("review") or {}).get("reviewer_email"), (x.get("review") or {}).get("reviewed_at")) if v))]
         for x in r.get("decision_history", [])], "No decision recorded."), False))
    parts.append(_section(f'Case timeline ({len(r["timeline"])})', _table(["When", "Event", "By"], [[_e(x["created_at"]), _e(str(x["event_type"]).replace("_", " ")), _e(x["actor"])] for x in r["timeline"]],
                                                                         "No events."), False))
    parts.append(_section("Confidence and limitations", "".join(f"<p>{_e(x)}</p>" for x in r["limitations"])))
    # Fixed, so that it stays on the screen and is repeated on every printed page (S12.17.06).
    sample = f'<p role="note" style="position:fixed;bottom:0;left:0;right:0;margin:0;padding:6px;text-align:center;font-weight:700;color:#fff;background:#b00020;z-index:9">{_e(r["sample"])}</p>' if r.get("sample") else ""
    digest = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
    page = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; '
            f'script-src \'sha256-{digest}\'; base-uri \'none\'; form-action \'none\'"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">'
            f'<title>AMLPro case report {_e(r["report_id"])}</title><style>{STYLE}</style></head><body>{sample}<header><h1>AMLPro case report</h1>'
            '<p class="muted">This file works without the internet and sends nothing. Only the explorer links open other websites, and those sites then see which transaction you look at.</p></header>'
            '<div id="tools"><div><input id="q" type="search" placeholder="Search address, transaction, name or text" aria-label="Search this report"><button type="button" id="clear">Clear</button>'
            '<button type="button" id="all">Open or close all</button><span id="n" class="muted" role="status"></span></div></div><main>' + "".join(parts) +
            f"</main><script>{SCRIPT}</script></body></html>")
    return page.encode("utf-8", "replace")
