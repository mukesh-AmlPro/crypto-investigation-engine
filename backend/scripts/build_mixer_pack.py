"""Build app/intel/label_packs/official_mixers.json from the mixer protocol's own published configuration.

    git clone --depth 1 https://github.com/tornadocash/tornado-cli /path/tornado-cli
    python scripts/build_mixer_pack.py /path/tornado-cli

The file is parsed as text (it is never executed). Only mainnet deployments of networks AMLPro supports are
kept. A mixer label says what a contract is; it is not a sanctions designation, and sanctions screening is
handled separately from official lists.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.chains.evm_config import EVM_CONFIG  # noqa: E402

CHAIN_TO_NETWORK = {cfg[2]: net for net, cfg in EVM_CONFIG.items()}
SOURCE_URL = "https://github.com/tornadocash/tornado-cli/blob/{commit}/config.js"


def parse(text: str):
    """Yield (chain_id, kind, symbol_or_None, denomination_or_None, address)."""
    blocks = re.split(r"\n    netId(\d+): \{", text)
    for i in range(1, len(blocks), 2):
        chain_id, body = int(blocks[i]), blocks[i + 1]
        for asset_body in re.split(r"\n      '[\w.]+': \{", body)[1:]:
            symbol = re.search(r"'symbol': '([^']+)'", asset_body)
            inst = re.search(r"'instanceAddress': \{(.*?)\}", asset_body, re.S)
            if symbol and inst:
                for denom, addr in re.findall(r"'([\d.]+)': '(0x[0-9a-fA-F]{40})'", inst.group(1)):
                    yield chain_id, "pool", symbol.group(1), denom, addr
        proxy = re.search(r"\n      proxy: '(0x[0-9a-fA-F]{40})'", body)
        if proxy:
            yield chain_id, "proxy", None, None, proxy.group(1)


def main(repo: str) -> None:
    root = Path(repo)
    commit = (root / ".git/HEAD").read_text().strip()
    if commit.startswith("ref:"):
        commit = (root / ".git" / commit.split()[1]).read_text().strip()
    url = SOURCE_URL.format(commit=commit)
    entries, seen = [], set()
    for chain_id, kind, symbol, denom, addr in parse((root / "config.js").read_text()):
        net = CHAIN_TO_NETWORK.get(chain_id)
        if not net or (net, addr.lower()) in seen:
            continue
        seen.add((net, addr.lower()))
        label = f"Tornado Cash {denom} {symbol} pool" if kind == "pool" else "Tornado Cash router (proxy)"
        entries.append({"network": net, "address": addr, "label": label, "category": "mixer",
                        "entity": "Tornado Cash", "source": "Tornado Cash CLI configuration", "source_url": url})
    entries.sort(key=lambda e: (e["network"], e["label"]))
    pack = {"pack": "official-mixer-contracts", "version": date.today().isoformat(),
            "description": "Mixer contracts listed in the mixer protocol's own published configuration, pinned to a commit.",
            "analyst_notes": "Mixer identification only. This label is not a sanctions designation: OFAC removed Tornado "
                             "Cash from the SDN list in March 2025. Sanctions status comes only from official sanctions lists.",
            "entries": entries}
    dest = Path(__file__).resolve().parents[1] / "app/intel/label_packs/official_mixers.json"
    dest.write_text(json.dumps(pack, indent=1) + "\n")
    print(f"{len(entries)} entries -> {dest}")


if __name__ == "__main__":
    main(sys.argv[1])
