"""Builds backend/app/intel/open_lists/ofac_address_dates.json: since when a public archive of OFAC's list holds each digital currency address.

Usage: git clone --branch lists --single-branch https://github.com/0xB10C/ofac-sanctioned-digital-currency-addresses DIR && python scripts/build_ofac_address_dates.py DIR DATE
The archive (MIT licence) keeps the addresses of OFAC's own file whenever they changed. Nothing is fetched here.
"""
import json
import subprocess
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "backend/app/intel/open_lists/ofac_address_dates.json"


def git(folder: str, *args: str) -> str:
    return subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, check=True).stdout


def build(folder: str, retrieved_at: str) -> dict:
    days, first, removed, before = [], {}, {}, set()
    for line in git(folder, "log", "--reverse", "--format=%H %cs").splitlines():
        commit, day = line.split()
        files = [f for f in git(folder, "ls-tree", "--name-only", commit).split() if f.startswith("sanctioned_addresses_") and f.endswith(".txt")]
        now = {a.strip() for f in files for a in git(folder, "show", f"{commit}:{f}").splitlines() if a.strip()}
        if not now:
            continue
        if not days or days[-1] != day:
            days.append(day)
        for address in now:
            first.setdefault(address, len(days) - 1)
            removed.pop(address, None)
        removed.update({a: len(days) - 1 for a in before - now})
        before = now
    return {"source": "https://github.com/0xB10C/ofac-sanctioned-digital-currency-addresses (branch lists)", "licence": "MIT, Copyright (c) 2021 0xB10C",
            "content": "The digital currency addresses of the OFAC SDN List, taken from OFAC's own file. One state is kept whenever the addresses changed.", "retrieved_at": retrieved_at, "editions": days, "first": dict(sorted(first.items())), "removed": dict(sorted(removed.items()))}


if __name__ == "__main__":
    TARGET.write_text(json.dumps(build(sys.argv[1], sys.argv[2]), separators=(",", ":")) + "\n", encoding="utf-8")
