"""Bundled open-licence off-chain lists: no key, no network call (roadmap S10.15).

* phishing_domains.txt.gz: crypto phishing domains from polkadot-js/phishing (Apache-2.0), built by
  scripts/build_open_scam_lists.py at a pinned commit.
* source_register.json: which off-chain sources may be used, on what terms, and which may not.
"""
from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
NOTE = "A community list at a fixed date. Listed is a lead to check, not proof; not listed does not mean safe."


@lru_cache(maxsize=1)
def meta() -> dict:
    return json.loads((HERE / "phishing_domains.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def domains() -> frozenset[str]:
    return frozenset(gzip.decompress((HERE / "phishing_domains.txt.gz").read_bytes()).decode("ascii").split())


@lru_cache(maxsize=1)
def register() -> dict:
    return json.loads((HERE / "source_register.json").read_text(encoding="utf-8"))


def check(domain: str) -> dict:
    """Is this host, or a parent domain of it, on the list? Shared hosting domains are never on it (see the build script)."""
    parts, listed = domain.lower().rstrip(".").split("."), domains()
    match = next((h for h in (".".join(parts[i:]) for i in range(len(parts) - 1)) if h in listed), None)
    m = meta()
    return {"listed": match is not None, "matched": match, "list_date": m["date"], "domains_in_list": m["domains"],
            "licence": m["licence"], "reference": m["url"], "note": NOTE}
