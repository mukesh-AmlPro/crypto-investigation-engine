#!/usr/bin/env python3
"""Rebuild the bundled open-licence scam lists from local clones (no network access).

  python3 scripts/build_open_scam_lists.py <polkadot-js/phishing clone> <MyEtherWallet/ethereum-lists clone>

Writes backend/app/intel/open_lists/phishing_domains.txt.gz + phishing_domains.json (domains) and
backend/app/intel/label_packs/community_mew_darklist.json (Ethereum addresses). Every output names the upstream commit.
"""
import gzip
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "backend/app/intel"
HOST = re.compile(r"^(?=.{4,253}$)(?:(?!-)[a-z0-9-]{1,63}(?<!-)\.)+(?!\d+$)[a-z0-9-]{2,63}$")


def commit(repo: Path) -> tuple[str, str]:
    out = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%H %cs"], check=True, capture_output=True, text=True).stdout.split()
    return out[0], out[1]


def host(value) -> str | None:
    """A bare host name. Entries with a path are left out: the whole site is not what was reported."""
    value = str(value).strip().lower().rstrip(".")
    value = value.split("://", 1)[-1].rstrip("/")
    try:
        value = value.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    return value if HOST.match(value) else None


def main(polkadot: Path, mew: Path) -> None:
    p_sha, p_date = commit(polkadot)
    m_sha, m_date = commit(mew)
    pjs = json.loads((polkadot / "all.json").read_text(encoding="utf-8"))
    shared = {h for h in (host(str(v).removeprefix("*.")) for v in pjs["allow"]) if h}
    p_hosts = {h for h in map(host, pjs["deny"]) if h} - shared
    lines = sorted(p_hosts)
    raw = ("\n".join(lines) + "\n").encode()
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=9) as f:
        f.write(raw)
    out = ROOT / "open_lists"
    (out / "phishing_domains.txt.gz").write_bytes(buf.getvalue())
    # MyEtherWallet's own URL list is not used: it is mostly "myetherwallet." plus every top-level domain, not reports.
    meta = {"name": "polkadot-js/phishing", "licence": "Apache-2.0", "commit": p_sha, "date": p_date, "domains": len(lines),
            "url": f"https://github.com/polkadot-js/phishing/blob/{p_sha}/all.json", "sha256": hashlib.sha256(raw).hexdigest(),
            "shared_hosts": sorted(shared),
            "changes": "Lower-cased and deduplicated; entries with a path and shared hosting domains left out."}
    (out / "phishing_domains.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8", newline="\n")

    addresses = mew / "src/addresses"
    light = {x["address"].lower() for x in json.loads((addresses / "addresses-lightlist.json").read_text(encoding="utf-8"))}
    entries, seen, no_reason = [], set(), 0
    for x in json.loads((addresses / "addresses-darklist.json").read_text(encoding="utf-8")):
        address, comment = x["address"].strip().lower(), " ".join(str(x.get("comment") or "").split())
        if not re.fullmatch(r"0x[0-9a-f]{40}", address) or address in light or address in seen:
            continue
        if len(comment) < 4:
            no_reason += 1
            continue
        seen.add(address)
        comment = re.sub(r"\S*@\S*", "[contact removed]", comment)[:300]
        entry = {"network": "ethereum", "address": address, "label": "Reported scam address (MyEtherWallet community list)",
                 "evidence_reference": f"List comment: {comment}"}
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(x.get("date") or "")):
            entry["publication_date"] = x["date"]
        entries.append(entry)
    pack = {"pack": "community-mew-darklist", "version": m_date, "classification": "COMMUNITY LABEL", "confidence": "low",
            "category": "scam", "relationship": "direct", "license": "MIT", "source_commit": m_sha,
            "source": "MyEtherWallet/ethereum-lists addresses-darklist", "last_verified": m_date,
            "source_url": f"https://github.com/MyEtherWallet/ethereum-lists/blob/{m_sha}/src/addresses/addresses-darklist.json",
            "description": f"Ethereum addresses reported by the MyEtherWallet community. {no_reason} entries without a stated reason were left out.",
            "analyst_notes": "A community report, mostly from 2017 and 2018, not an official finding. The report does not prove who controls "
                             "the address; confirm with other evidence.", "entries": entries}
    (ROOT / "label_packs/community_mew_darklist.json").write_text(json.dumps(pack, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(len(lines), "domains;", len(entries), "addresses;", no_reason, "addresses without a reason left out")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
