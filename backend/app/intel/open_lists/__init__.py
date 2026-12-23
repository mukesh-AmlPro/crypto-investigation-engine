"""Bundled open-licence off-chain lists: no key, no network call (roadmap S10.15).

* phishing_domains.txt.gz: crypto phishing domains from polkadot-js/phishing (Apache-2.0), built by
  scripts/build_open_scam_lists.py at a pinned commit.
* solana_liquidity_removed.tsv.gz: Solana tokens from the SolRPDS study (CC BY 4.0) whose pool liquidity was taken out and whose
  trading then stopped, built by scripts/build_solrpds_signals.py. A research signal, never a scam label or part of a score.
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
def solana_meta() -> dict:
    return json.loads((HERE / "solana_liquidity_removed.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _solana_tokens() -> dict[str, tuple[int, str, str]]:
    rows = (line.split("\t") for line in gzip.decompress((HERE / "solana_liquidity_removed.tsv.gz").read_bytes()).decode("ascii").splitlines())
    return {mint: (int(pools), first, last) for mint, pools, first, last in rows}


def solana_token(mint: str) -> dict | None:
    """What the study observed about one token. Solana addresses are case-sensitive."""
    found = _solana_tokens().get(mint)
    if not found:
        return None
    m, (pools, first, last) = solana_meta(), found
    return {"dataset": "SolRPDS study", "pools": pools, "first_day": first, "last_day": last, "cutoff": m["cutoff"], "licence": m["licence"],
            "reference": m["url"], "credit": m["credit"],
            "text": (f"SolRPDS study: at least 95% of the liquidity added to {pools} pool{'' if pools == 1 else 's'} of this token was taken out "
                     f"(last pool activity {last}) and trading had stopped by {m['cutoff']}. This pattern occurs in rug pulls and also when a "
                     "project is abandoned. It is not proof.")}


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
