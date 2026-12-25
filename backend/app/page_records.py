"""Websites in browser recordings (HAR files) that investigators keep as evidence, and the marks of a scam kit that several of them share (roadmap S10.11.03).

A HAR file is what a browser saves under "Save all as HAR": the page and every script, as they were received. Only files that are already in the evidence of cases the
person may open are read, after their SHA-256 is checked. Nothing is fetched. Common libraries, content networks and well-known services are left out, because
strangers share them. A shared mark means that two sites use the same part. Kits are sold, copied and stolen, so it does not show one operator, and no person is named.
"""
import base64
import binascii
import hashlib
import json
import re
from collections import Counter, OrderedDict, defaultdict
from html.parser import HTMLParser
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends

from app import audit
from app.auth import get_current_user
from app.case_campaign import OWN_PAGES, POOLS, _host, _platform, _references, _visible
from app.case_intake import TOKEN_RE
from app.case_management import ensure_case
from app.chains.evm import EVM_CONFIG
from app.chains.validation import detect
from app.db import connect
from app.evidence_vault import _read_and_verify, ensure_vault_schema
from app.intel.asset_registry import issuer_asset_records
from app.intel.burn_addresses import is_nobody
from app.intel.labels import labels_for

router = APIRouter(prefix="/api/v1/cases", tags=["Evidence"])
MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES, MAX_ENTRIES, MAX_SCRIPT, MAX_ADDRESSES, MAX_SHOWN = 25, 10_000_000, 60_000_000, 3000, 3_000_000, 60, 100
MIN_SCRIPT, MIN_TAGS, MAX_TAGS = 200, 40, 5000  # tiny scripts and nearly empty pages look alike by chance
CHECKED = {"bitcoin", "litecoin", "dogecoin", "bitcoin-cash", "tron", "xrp-ledger"}  # formats with a checksum: random text in a script does not pass
COMMON_HOSTS = ("cdnjs.cloudflare.com", "cdn.jsdelivr.net", "unpkg.com", "code.jquery.com", "googleapis.com", "gstatic.com", "google.com", "googletagmanager.com", "google-analytics.com", "doubleclick.net",
                "googlesyndication.com", "facebook.net", "cloudflareinsights.com", "challenges.cloudflare.com", "hcaptcha.com", "bootstrapcdn.com", "fontawesome.com", "jsdelivr.net", "esm.sh", "skypack.dev",
                "yandex.ru", "hotjar.com", "clarity.ms", "tawk.to", "crisp.chat", "livechatinc.com", "intercom.io", "intercomcdn.com", "zdassets.com", "stripe.com", "paypal.com", "shopify.com", "wp.com", "tradingview.com",
                "tiktok.com", "twitter.com", "twimg.com", "polyfill.io", "sentry-cdn.com", "walletconnect.com", "walletconnect.org", "coinbase.com")
COMMON_PATHS = ("/wp-includes/", "/wp-content/plugins/", "/cdn-cgi/", "/_next/static/chunks/framework", "/_next/static/chunks/polyfills", "/_next/static/chunks/webpack")
# file name -> package name at npm; the names that a version check may use
PACKAGES = {"jquery": "jquery", "jquery-ui": "jquery-ui", "jquery-migrate": "jquery-migrate", "jquery-validation": "jquery-validation", "bootstrap": "bootstrap", "bootstrap.bundle": "bootstrap", "popper": "popper.js", "vue": "vue",
            "react": "react", "react-dom": "react-dom", "angular": "angular", "lodash": "lodash", "underscore": "underscore", "moment": "moment", "axios": "axios", "handlebars": "handlebars", "dompurify": "dompurify",
            "purify": "dompurify", "swiper": "swiper", "swiper-bundle": "swiper", "slick": "slick-carousel", "ethers": "ethers", "web3": "web3", "chart": "chart.js", "chart.js": "chart.js", "backbone": "backbone", "knockout": "knockout",
            "mustache": "mustache", "marked": "marked", "d3": "d3", "three": "three", "gsap": "gsap", "socket.io": "socket.io-client", "select2": "select2", "sweetalert2": "sweetalert2", "toastr": "toastr", "owl.carousel": "owl.carousel",
            "qrcode": "qrcode", "clipboard": "clipboard", "crypto-js": "crypto-js", "aos": "aos", "alpinejs": "alpinejs", "htmx.org": "htmx.org", "htmx": "htmx.org"}
NAMES = "|".join(sorted((re.escape(n) for n in PACKAGES), key=len, reverse=True))
VERSION = r"(\d{1,3}\.\d{1,4}(?:\.\d{1,5})?(?:-[0-9A-Za-z.]{1,20})?)"
TAIL = r"(?:[.-](?:slim|min|umd|esm|prod|production|global|bundle|pkgd|all|full|core))*"
IN_NAME = re.compile(rf"(?i)^({NAMES})(?:[-.]v?{VERSION}?)?{TAIL}\.m?js$")
IN_PATH = re.compile(rf"(?i)/(?:npm/)?({NAMES})(?:@|/)v?{VERSION}(?:/|$)")
BANNER = re.compile(rf"(?i)^\s*/\*[!*]?[\s*]*(?:@license\s+|@preserve\s+)?({NAMES}|jquery ui|jquery migrate|vue\.js|popper\.js|chart\.js)\s+(?:-\s+)?v?{VERSION}\b")
IDS = (("analytics id", re.compile(r"\b(UA-\d{4,10}-\d{1,3}|G-[A-Z0-9]{10}|GTM-[A-Z0-9]{5,9}|AW-\d{9,11})\b")),
       ("analytics id", re.compile(r"\bym\(\s*(\d{6,9})\s*,\s*[\"']init")), ("analytics id", re.compile(r"\bfbq\(\s*[\"']init[\"']\s*,\s*[\"'](\d{10,20})[\"']")), ("analytics id", re.compile(r"\bhjid\s*[:=]\s*(\d{5,9})\b")),
       ("contact id", re.compile(r"\bembed\.tawk\.to/([0-9a-f]{24})\b")), ("contact id", re.compile(r"CRISP_WEBSITE_ID\s*=\s*[\"']([0-9a-f-]{36})")), ("contact id", re.compile(r"__lc\.license\s*=\s*(\d{5,10})")),
       ("contact id", re.compile(r"(?i)\b((?:t\.me|telegram\.me)/(?!share\b|s/|joinchat\b)[A-Za-z0-9_]{5,32})\b")))
KINDS = {"script": "Script with the same content", "page skeleton": "Page with the same structure", "address": "Wallet or contract in the page or its scripts", "analytics id": "Id of a visitor counter", "contact id": "Id of a chat widget or Telegram name"}
NOTES = (
    "A shared mark means that two recorded sites use the same part. Kits are sold, copied and stolen, so this does not show that one person or group runs both sites.",
    "Common libraries, content networks, plugins and well-known services are left out by name. A common part that is not on that list can still appear here.",
    "Only recordings in cases that you can open are compared. No shared mark does not show that sites are unrelated: a changed letter gives a script another fingerprint.")


class _Tags(HTMLParser):
    """The order and nesting of the page's elements, without text, names and addresses."""
    EMPTY = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.order, self.depth = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "meta", "link") or len(self.order) >= MAX_TAGS:
            return
        self.order.append(f"{min(self.depth, 99)}{tag}")
        self.depth += tag not in self.EMPTY

    def handle_endtag(self, tag):
        if tag not in ("script", "style") and tag not in self.EMPTY:
            self.depth = max(0, self.depth - 1)


def skeleton(html: str) -> str | None:
    parser = _Tags()
    try:
        parser.feed(html)
    except (AssertionError, ValueError):
        return None
    return hashlib.sha256(" ".join(parser.order).encode()).hexdigest() if len(parser.order) >= MIN_TAGS else None


def library(url: str, body: str | None) -> tuple[str, str | None] | None:
    """(package, version or None) when the address or the first comment of the script names a known library. A version is never guessed."""
    parts = urlsplit(url)
    name = parts.path.rsplit("/", 1)[-1]
    path, file, banner = IN_PATH.search(parts.path), IN_NAME.match(name), BANNER.match((body or "")[:400])
    if banner:
        word = banner[1].lower()
        return PACKAGES.get(word) or {"jquery ui": "jquery-ui", "jquery migrate": "jquery-migrate", "vue.js": "vue", "popper.js": "popper.js", "chart.js": "chart.js"}[word], banner[2]
    if file:
        asked = re.search(rf"(?:^|&)ver={VERSION}(?:&|$)", parts.query) if "/wp-includes/" in parts.path else None  # WordPress writes the version of its own copy there
        inner = path[2] if path and PACKAGES[path[1].lower()] == PACKAGES[file[1].lower()] else None
        return PACKAGES[file[1].lower()], file[2] or inner or (asked[1] if asked else None)
    return (PACKAGES[path[1].lower()], path[2]) if path and name.lower().endswith((".js", ".mjs")) and _common_host(parts.hostname) else None


def _common_host(host: str | None) -> bool:
    return bool(host) and any(host == h or host.endswith("." + h) for h in COMMON_HOSTS)


def base(host: str) -> str:
    """The part of a host name that one owner registers. Pages of a hosting platform count alone."""
    labels = host.split(".")
    if any(host.endswith("." + p) for p in OWN_PAGES):
        return host
    keep = 3 if len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in ("co", "com", "org", "net", "gov", "ac", "edu", "in") else 2
    return ".".join(labels[-keep:])


def _body(entry: dict) -> str | None:
    content = (entry.get("response") or {}).get("content") or {}
    text = content.get("text")
    if not isinstance(text, str) or not text or len(text) > MAX_SCRIPT * 2:
        return None
    if content.get("encoding") == "base64":
        try:
            text = base64.b64decode(text, validate=True).decode("utf-8", "replace")
        except (binascii.Error, ValueError):
            return None
    return text[:MAX_SCRIPT] or None


def addresses(text: str) -> set[str]:
    found = set()
    for m in TOKEN_RE.finditer(text):
        if len(found) >= MAX_ADDRESSES:
            break
        nets = detect(m[0])
        if any(n in EVM_CONFIG for n in nets):
            found.add(m[0].lower())
        elif CHECKED.intersection(nets):
            found.add(m[0])
    return found


def read_har(data: bytes) -> list[dict] | None:
    """The sites of one recording, or None when the file is no HAR."""
    try:
        log = json.loads(data.decode("utf-8-sig")).get("log")
        if not isinstance(log["entries"], list):
            return None
        entries = [e for e in log["entries"][:MAX_ENTRIES] if isinstance(e, dict) and isinstance(e.get("request"), dict)]
    except (ValueError, RecursionError, AttributeError, TypeError, KeyError):
        return None
    pages, sites, last = {}, {}, None
    for e in entries:
        url, response = str(e["request"].get("url") or ""), e.get("response") if isinstance(e.get("response"), dict) else {}
        content = response.get("content") if isinstance(response.get("content"), dict) else {}
        kind, ref = str(content.get("mimeType") or "").lower(), str(e.get("pageref") or "")
        if "html" in kind and response.get("status") == 200 and (host := _host(url)) and not _common_host(host) and (not ref or ref not in pages):
            last = sites.setdefault(host, {"site": host, "recorded_at": str(e.get("startedDateTime") or "")[:40] or None, "marks": {}, "libraries": {}, "scripts": 0, "left_out": 0, "without_content": 0})
            if ref:
                pages[ref] = last
            text = _body(e)
            if text is None:
                last["without_content"] += 1
                continue
            if shape := skeleton(text):
                last["marks"].setdefault(("page skeleton", shape), "")
            _named(last, text)
        elif ("javascript" in kind or "ecmascript" in kind or urlsplit(url).path.lower().endswith((".js", ".mjs"))) and (site := pages.get(ref) or last):
            site["scripts"] += 1
            text, parts = _body(e), urlsplit(url)
            if known := library(url, text):
                site["libraries"].setdefault(known, f"{parts.hostname or ''}{parts.path}"[-200:])
                site["left_out"] += 1
            elif _common_host(parts.hostname) or any(p in parts.path for p in COMMON_PATHS):
                site["left_out"] += 1
            elif text is None:
                site["without_content"] += 1
            else:
                if len(text) >= MIN_SCRIPT:
                    site["marks"].setdefault(("script", hashlib.sha256(text.encode()).hexdigest()), parts.path.rsplit("/", 1)[-1][:80])
                _named(site, text)
    return list(sites.values())


def _named(site: dict, text: str) -> None:
    for value in addresses(text):
        site["marks"].setdefault(("address", value), "")
    for kind, pattern in IDS:
        for m in list(pattern.finditer(text))[:20]:
            site["marks"].setdefault((kind, m[1].lower() if "/" in m[1] else m[1]), "")


_READ: OrderedDict = OrderedDict()  # sha256 of the file -> what was read from it


def recordings(db, user: dict, case_id: str) -> dict:
    """Every site that is recorded in this case or in another case that the person can open. This case's files come first."""
    ensure_vault_schema(db)
    cases = {c["id"]: c for c in _visible(db, user)}
    if case_id not in cases:
        cases[case_id] = dict(db.execute("SELECT id, title, status, network, subject_address, created_at FROM cases WHERE id=?", (case_id,)).fetchone())
    marks = ",".join("?" * len(cases))
    files = db.execute(f"""SELECT * FROM evidence_files WHERE case_id IN ({marks}) AND deleted_at IS NULL AND lower(original_filename) LIKE '%.json'
                           ORDER BY case_id<>?, uploaded_at DESC""", (*cases, case_id)).fetchall()
    out, used, problems, other = [], 0, [], 0
    for i, f in enumerate(files):
        size = f["size_bytes"]
        if size > MAX_FILE_BYTES or i >= MAX_FILES or used + size > MAX_TOTAL_BYTES:
            problems.append({"filename": f["original_filename"], "case_id": f["case_id"], "reason": "larger than 10 MB" if size > MAX_FILE_BYTES else "above the limit of one comparison"})
            continue
        used += size
        if f["sha256"] not in _READ:
            data, result = _read_and_verify(f)
            if data is None:
                problems.append({"filename": f["original_filename"], "case_id": f["case_id"], "reason": f"not read: {result['status'].replace('_', ' ')}"})
                continue
            _READ[f["sha256"]] = read_har(data)
            if len(_READ) > 100:
                _READ.popitem(last=False)
        sites = _READ[f["sha256"]]
        if sites is None:
            other += 1
            continue
        out += [{**s, "case_id": f["case_id"], "file_id": f["id"], "filename": f["original_filename"], "sha256": f["sha256"]} for s in sites]
    for cid, n in Counter(s["case_id"] for s in {x["file_id"]: x for x in out}.values()).items():
        audit.record(db, "evidence.recordings_read", actor=user, target_type="case", target_id=cid, details={"case_id": cid, "files": n, "asked_from": case_id})
    db.commit()
    return {"cases": cases, "sites": out, "not_read": problems, "other_files": other}


def kit_marks(db, case_id: str, user: dict) -> dict:
    got = recordings(db, user, case_id)
    cases, sites = got["cases"], [s for s in got["sites"] if not _platform(s["site"])]
    holders = defaultdict(dict)
    for s in sites:
        for mark, name in s["marks"].items():
            holders[mark].setdefault(base(s["site"]), []).append((s, name))
    here = {base(s["site"]) for s in sites if s["case_id"] == case_id}
    shared = {m: by for m, by in holders.items() if len(by) > 1 and here & set(by)}
    values = [v for k, v in shared if k == "address"]
    issued, pooled = {r["identifier"].lower(): r["symbol"] for r in issuer_asset_records()}, {}
    networks = {v: detect(v) for v in values}
    for net in {n for ns in networks.values() for n in ns if n in EVM_CONFIG or n in CHECKED}:
        for a, xs in labels_for(db, net, [v for v in values if net in networks[v]], user.get("tenant_id", "default")).items():
            if known := next((x for x in xs if x.get("category") in POOLS), None):
                pooled[a] = known["label"]
    for v in values:
        if is_nobody(v) or v.lower() in issued:
            pooled[v] = f"{issued[v.lower()]} token" if v.lower() in issued else "zero or burn address"
    refs = _references(db, list(cases.values())[:1000]) if values else {}
    recorded = lambda v: sorted({cid for cid, items in refs.items() for k in items if k[0] == "wallet" and k[2].lower() == v.lower()})
    rows, left_out = [], []
    for (kind, value), by in shared.items():
        if kind == "address" and value in pooled:
            left_out.append({"value": value, "why": pooled[value]})
            continue
        names = sorted({name for found in by.values() for _, name in found if name})
        rows.append({"kind": kind, "value": value, "names": names[:5], "sites": [{"site": s["site"], "case_id": s["case_id"], "case": cases[s["case_id"]]["title"], "filename": s["filename"], "recorded_at": s["recorded_at"]}
                                                                              for found in by.values() for s in list({x["site"] + x["case_id"]: x for x, _ in found}.values())[:3]][:30],
                     "site_count": len(by), "recorded_in_cases": [{"id": c, "title": cases[c]["title"]} for c in recorded(value)] if kind == "address" else []})
    order = list(KINDS)
    rows.sort(key=lambda r: (-r["site_count"], order.index(r["kind"]), r["value"]))
    pairs = Counter()
    for r in rows:
        bases = sorted({base(s["site"]) for s in r["sites"]})
        pairs.update((a, b) for i, a in enumerate(bases) for b in bases[i + 1:] if {a, b} & here)
    return {"case_id": case_id, "kinds": KINDS, "marks": rows[:MAX_SHOWN], "mark_count": len(rows), "pairs": [{"sites": list(p), "marks": n} for p, n in pairs.most_common(50)],
            "sites": [{"site": s["site"], "case_id": s["case_id"], "filename": s["filename"], "recorded_at": s["recorded_at"], "scripts": s["scripts"], "left_out": s["left_out"], "without_content": s["without_content"], "marks": len(s["marks"])}
                      for s in got["sites"] if s["case_id"] == case_id][:50], "sites_compared": len({base(s["site"]) for s in sites}), "platforms_left_out": len(got["sites"]) - len(sites), "services_left_out": left_out[:50],
            "not_read": got["not_read"][:50], "other_files": got["other_files"], "notes": list(NOTES)}


@router.get("/{case_id}/kit-marks")
def case_kit_marks(case_id: str, user=Depends(get_current_user)):
    with connect() as db:
        ensure_case(db, case_id, user, allow_reviewer=True)
        return kit_marks(db, case_id, user)
