"""Offline research comparison of two permitted official advisory extracts.

The reviewer must verify the exact official URL and reuse rights independently.
Each UTF-8 JSON file contains url, observed_at (ISO timestamp with offset),
complete (true only for a successful full extract), title and body (plain text).
Compare the same advisory with the same extraction method. No fetching, storage
or automatic risk decisions. A change requires human review.
"""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

MAX_BYTES = 256 * 1024


def read_snapshot(path, url):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError
    data = json.loads(raw.decode("utf-8"))
    if (not isinstance(data, dict) or data.get("complete") is not True
            or data.get("url") != url):
        raise ValueError
    observed = datetime.fromisoformat(data["observed_at"].replace("Z", "+00:00"))
    if observed.tzinfo is None:
        raise ValueError
    hashes = {}
    for field in ("title", "body"):
        value = data[field]
        if not isinstance(value, str) or not value.strip():
            raise ValueError
        text = " ".join(value.split())
        hashes[field] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return observed, hashes


def compare(url, before, after):
    try:
        source = urlsplit(url)
        if (source.scheme != "https" or not source.hostname or source.username is not None
                or source.fragment or source.port not in (None, 443)
                or any(c.isspace() or c == "\\" for c in url)):
            raise ValueError
        start, old = read_snapshot(before, url)
        end, new = read_snapshot(after, url)
        if end <= start:
            raise ValueError
    except (OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError, OverflowError):
        return {"status": "inconclusive"}
    changes = [field for field in old if old[field] != new[field]]
    return {"status": "changed" if changes else "unchanged", "changed_fields": changes,
            "before": start.isoformat(), "after": end.isoformat(), "source_host": source.hostname}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed_url")
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    result = compare(args.reviewed_url, args.before, args.after)
    print(json.dumps(result))
    raise SystemExit(2 if result["status"] == "inconclusive" else 0)
