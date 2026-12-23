#!/usr/bin/env python3
"""Rebuild the bundled index of SEC litigation releases that name a company (US government data). No network access.

  python3 scripts/build_sec_cases.py <folder with the saved list pages *.html>

Save https://www.sec.gov/enforcement-litigation/litigation-releases?page=N for every page, at most one request a second, with a user agent that
names AMLPro. Captions mostly name people. Only parties that end in a company form (Inc, LLC, Ltd ...) are kept; every other name is dropped, so
a release about people only is not in the index, and neither is an organisation written without a company form.
"""
import gzip
import hashlib
import html
import io
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "backend/app/intel/open_lists"
PAGE = "https://www.sec.gov/enforcement-litigation/litigation-releases"
SHORT = "enforcement-litigation/litigation-releases/"
ROW = re.compile(r"<time datetime=\"(\d{4}-\d{2}-\d{2})[^>]*>.*?release-view__respondents'><a href='(?:https?://www\.sec\.gov)?/([^']+)'>(.*?)</a>", re.S)
FORM = (r"(?:Inc|Incorporated|LLC|L\.L\.C|Ltd|Limited|Corp|Corporation|L\.?P|LLP|L\.L\.P|LLLP|PLC|P\.L\.C|Co|Company|S\.?A|A\.?G|GmbH|N\.?V|B\.?V|"
        r"Pte|Pty|S\.?p\.?A|Ltda|S\.?A\.?R\.?L)\.?")
ALIAS = re.compile(r"\b(?:d/?b/?a|f/?k/?a|n/?k/?a|a/?k/?a|d\.b\.a|f\.k\.a|n\.k\.a|a\.k\.a)\b\.?", re.I)


def companies(caption: str) -> list[str]:
    text = re.sub(r",\s*(" + FORM + r")(?=[\s,;.)]|$)", r" \1", re.sub(r"\bet al\.?", "", caption, flags=re.I))
    out = []
    for party in re.split(r"\s*[;,()]\s*|\s+and\s+|\s+v\.?s?\.?\s+|^and\s+|\s+in the matter of\s+", text, flags=re.I):
        for name in ALIAS.split(party):
            name = re.sub(r"^(?:and\s+|[js]r\.?\s+|above:\s*|relief defendants?\s+)+", "", name.strip(" ,.;&:-"), flags=re.I)
            words = name.split()
            if 2 <= len(words) <= 12 and re.search(r"\s" + FORM + r"$", name) and not re.search(r"\bunknown\b", name, re.I) and name not in out:
                out.append(name)
    return out


def main(folder: Path) -> None:
    rows = {}
    for page in folder.glob("*.html"):
        for day, path, caption in ROW.findall(page.read_text(encoding="utf-8")):
            rows[path] = (day, " ".join(html.unescape(re.sub(r"<[^>]+>", "", caption)).split()))
    lines = []
    for path, (day, caption) in sorted(rows.items(), key=lambda x: (x[1][0], x[0]), reverse=True):
        found = companies(caption)
        if found and re.fullmatch(r"[A-Za-z0-9/._-]{8,120}", path) and ".." not in path:
            lines.append("\t".join((path.replace(SHORT, "~", 1), day, *found)))
    body = ("\n".join(lines) + "\n").encode()
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=9) as f:
        f.write(body)
    (OUT / "sec_company_cases.tsv.gz").write_bytes(buf.getvalue())
    days = [day for day, _ in rows.values()]
    meta = {"name": "US SEC litigation releases naming a company", "licence": "US government work", "updated": max(days), "since": min(days)[:4], "releases_read": len(rows),
            "releases": len(lines), "companies": len({n for x in lines for n in x.split("\t")[2:]}), "url": PAGE, "sha256": hashlib.sha256(body).hexdigest(),
            "changes": "Only company names, release identifiers and dates kept; names of people left out."}
    (OUT / "sec_company_cases.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(len(lines), "of", len(rows), "releases;", meta["companies"], "companies")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
