"""Writes the bundled start of the Tether freeze list (roadmap S7.18.03): events of the USDT contract on TRON, read from TronGrid without a key.
Run: PYTHONPATH=. python scripts/build_tron_freezes.py all_events.json   (the file is the answer of issuer_freezes.read_events for each event)
"""
import gzip
import json
import sys
from pathlib import Path

from app.intel import issuer_freezes as f

rows = f.fold(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
lines = ["\t".join(str(r[k] or "") for k in f.COLUMNS) for r in sorted(rows.values(), key=lambda r: (r["frozen_at"], r["address"]))]
f.BUNDLE.write_bytes(gzip.compress("\n".join(lines).encode("ascii"), 9, mtime=0))
print(len(lines), "addresses", f.BUNDLE.stat().st_size, "bytes")
