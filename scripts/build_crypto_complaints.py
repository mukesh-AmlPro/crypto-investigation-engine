#!/usr/bin/env python3
"""Rebuild the bundled crypto complaint counts from the US CFPB complaint database (CC0). No network access.

  python3 scripts/build_crypto_complaints.py <crypto.csv> <last_updated date from the API, YYYY-MM-DD>

Download the CSV from the official search API with the product filters "Money transfer, virtual currency, or money service•Virtual
currency" and "Virtual currency", format=csv, no_aggs=true, size=30000. Only the company, issue and year received are read: postcode, state,
personal tags and complaint numbers are left out, so no row about one consumer is kept.
"""
import csv
import gzip
import hashlib
import io
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "backend/app/intel/open_lists"
PAGE = "https://www.consumerfinance.gov/data-research/consumer-complaints/"


def main(source: Path, updated: str) -> None:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", updated):
        raise SystemExit("Give the database date as YYYY-MM-DD")
    issues, years, last, ids = defaultdict(Counter), defaultdict(Counter), {}, set()
    for r in csv.DictReader(io.StringIO(source.read_text(encoding="utf-8-sig"))):
        company, day = " ".join(r["Company"].split()), r["Date received"][:10]
        if not company or r["Complaint ID"] in ids:
            continue
        ids.add(r["Complaint ID"])
        issues[company][r["Issue"]] += 1
        years[company][day[:4]] += 1
        last[company] = max(last.get(company, ""), day)
    companies = {c: {"total": sum(issues[c].values()), "last": last[c], "issues": dict(issues[c].most_common()), "years": dict(sorted(years[c].items()))}
                 for c in sorted(issues)}
    body = json.dumps(companies, ensure_ascii=False, separators=(",", ":")).encode()
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=9) as f:
        f.write(body)
    (OUT / "crypto_complaints.json.gz").write_bytes(buf.getvalue())
    meta = {"name": "US CFPB consumer complaints about virtual currency", "licence": "CC0", "updated": updated, "complaints": len(ids), "companies": len(companies),
            "first_year": min(y for c in years.values() for y in c), "url": PAGE, "sha256": hashlib.sha256(body).hexdigest(),
            "changes": "Counted per company, issue and year; postcode, state, tags and complaint numbers left out."}
    (OUT / "crypto_complaints_meta.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(len(ids), "complaints,", len(companies), "companies")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
