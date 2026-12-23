#!/usr/bin/env python3
"""Rebuild the bundled Solana liquidity-removal list from a local copy of DeFiLab/SolRPDS (CC BY 4.0). No network access.

  python3 scripts/build_solrpds_signals.py <folder with the dataset's CSV files> <dataset revision>

A token is kept only when the study marks it Inactive in every file and pool (never Active), and at least 95% of the liquidity added to
one of its pools was taken out. That is weaker than "scam": the authors call inactivity a signal, not definitive evidence.
"""
import csv
import gzip
import hashlib
import io
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "backend/app/intel/open_lists"
MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
FILES = ("2021.csv", "2022.csv", "2023.csv", "Jan_2024-Nov_2024.csv")


def number(value) -> Decimal | None:
    try:
        d = Decimal(value)
    except (InvalidOperation, TypeError):
        return None
    return d if d.is_finite() and d > 0 else None


def main(folder: Path, revision: str) -> None:
    active, inactive, rows, digests = set(), {}, 0, {}
    for name in FILES:
        raw = (folder / name).read_bytes()
        digests[name] = hashlib.sha256(raw).hexdigest()
        for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
            if not r["MINT"] or not MINT.fullmatch(r["MINT"]):
                continue
            rows += 1
            if r["INACTIVITY_STATUS"] != "Inactive":
                active.add(r["MINT"])
                continue
            inactive.setdefault(r["MINT"], []).append(r)
    lines = []
    for mint in sorted(set(inactive) - active):
        pools = {}
        for r in inactive[mint]:
            added, removed = number(r["TOTAL_ADDED_LIQUIDITY"]), number(r["TOTAL_REMOVED_LIQUIDITY"])
            if added and removed and removed >= added * Decimal("0.95"):
                pools[r["LIQUIDITY_POOL_ADDRESS"]] = (r["FIRST_POOL_ACTIVITY_TIMESTAMP"][:10], r["LAST_POOL_ACTIVITY_TIMESTAMP"][:10])
        if pools:
            lines.append("\t".join((mint, str(len(pools)), min(p[0] for p in pools.values()), max(p[1] for p in pools.values()))))
    body = ("\n".join(lines) + "\n").encode()
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=9) as f:
        f.write(body)
    (OUT / "solana_liquidity_removed.tsv.gz").write_bytes(buf.getvalue())
    meta = {"name": "SolRPDS", "licence": "CC BY 4.0", "revision": revision, "cutoff": "2024-11-01", "tokens": len(lines), "source_rows": rows,
            "url": f"https://huggingface.co/datasets/DeFiLab/SolRPDS/tree/{revision}", "licence_url": "https://creativecommons.org/licenses/by/4.0/",
            "credit": "Alhaidari, Kalal, Palanisamy and Sural (2025), SolRPDS: A Dataset for Analyzing Rug Pulls in Solana Decentralized Finance, "
                      "ACM CODASPY '25, https://doi.org/10.1145/3714393.3726487",
            "sha256": hashlib.sha256(body).hexdigest(), "source_sha256": digests,
            "changes": "Reduced to tokens never marked active whose pool lost at least 95% of its added liquidity; pool count and dates kept."}
    (OUT / "solana_liquidity_removed.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(len(lines), "tokens from", rows, "rows")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
