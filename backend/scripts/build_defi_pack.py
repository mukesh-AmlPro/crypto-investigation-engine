"""Build app/intel/label_packs/official_defi.json from the protocols' own published deployment lists.

Run with local clones of the three official repositories (read-only, public):

    git clone --depth 1 https://github.com/Uniswap/docs            /path/uniswap-docs
    git clone --depth 1 https://github.com/bgd-labs/aave-address-book /path/aave-address-book
    git clone --depth 1 https://github.com/balancer/balancer-deployments /path/balancer-deployments
    python scripts/build_defi_pack.py /path/uniswap-docs /path/aave-address-book /path/balancer-deployments

Every entry records the exact file it was copied from. Nothing is typed by hand, and no address is
inferred: an address that is not in the operator's list is not in the pack.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.chains.evm_config import EVM_CONFIG  # noqa: E402

ADDR = re.compile(r"`(0x[0-9a-fA-F]{40})`")
CHAIN_TO_NETWORK = {cfg[2]: net for net, cfg in EVM_CONFIG.items()}
UNI = "https://github.com/Uniswap/docs/blob/main/"
AAVE = "https://github.com/bgd-labs/aave-address-book/blob/main/"
BAL = "https://github.com/balancer/balancer-deployments/blob/master/"

# Contracts an investigator meets in a fund flow; helper and admin contracts are left out on purpose.
UNI_KEEP = ("Factory", "Router", "PositionManager", "PoolManager", "Permit2")
UNI_SKIP = ("Descriptor", "ProxyAdmin", "Multicall", "TickLens", "Quoter", "Migrator", "Staker",
            "TransparentUpgradeableProxy", "StateView", "PositionDescriptor")
V2_NAMES = {"Mainnet": "ethereum", "Unichain": "unichain", "Arbitrum": "arbitrum-one", "Avalanche": "avalanche-c",
            "BNB Chain": "bnb-smart-chain", "Base": "base", "Optimism": "optimism", "Polygon": "polygon",
            "WorldChain": "worldchain"}
V3_FILES = {"ethereum": "ethereum", "arbitrum": "arbitrum-one", "avalanche": "avalanche-c", "base": "base",
            "bnb": "bnb-smart-chain", "celo": "celo", "optimism": "optimism", "polygon": "polygon",
            "unichain": "unichain", "world-chain": "worldchain", "zksync": "zksync-era"}
AAVE_FILES = {"AaveV3Ethereum": "ethereum", "AaveV3Polygon": "polygon", "AaveV3Arbitrum": "arbitrum-one",
              "AaveV3Optimism": "optimism", "AaveV3Avalanche": "avalanche-c", "AaveV3BNB": "bnb-smart-chain",
              "AaveV3Base": "base", "AaveV3Scroll": "scroll", "AaveV3Celo": "celo", "AaveV3ZkSync": "zksync-era",
              "AaveV3Sonic": "sonic", "AaveV3Metis": "metis", "AaveV3Mantle": "mantle", "AaveV3Soneium": "soneium",
              "AaveV2Ethereum": "ethereum", "AaveV2Polygon": "polygon", "AaveV2Avalanche": "avalanche-c"}
BAL_FILES = {"mainnet": "ethereum", "arbitrum": "arbitrum-one", "avalanche": "avalanche-c", "base": "base",
             "bsc": "bnb-smart-chain", "optimism": "optimism", "polygon": "polygon"}
BAL_KEEP = {"Vault", "Router", "BatchRouter"}


def uni_label(name: str, version: str) -> str:
    if "Universal" in name:  # one router serves v2, v3 and v4 pools: no protocol version in its label
        suffix = name.split("Router", 1)[1].strip()
        return "Uniswap Universal Router" + (f" {suffix}" if suffix else "")
    if name == "Permit2":
        return "Uniswap Permit2"
    return "Uniswap " + version + " " + re.sub(r"^UniswapV\d", "", name)


def entry(network, address, label, entity, source, url):
    return {"network": network, "address": address, "label": label, "category": "defi", "entity": entity,
            "source": source, "source_url": url}


def uniswap(root: Path):
    out = []
    v2 = root / "content/protocols/v2/deployments.mdx"
    for line in v2.read_text().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and cells[0] in V2_NAMES:
            addrs = [ADDR.search(c) for c in cells[1:3]]
            if all(addrs):
                net = V2_NAMES[cells[0]]
                url = UNI + str(v2.relative_to(root))
                out.append(entry(net, addrs[0].group(1), "Uniswap V2 Factory", "Uniswap", "Uniswap documentation", url))
                out.append(entry(net, addrs[1].group(1), "Uniswap V2 Router02", "Uniswap", "Uniswap documentation", url))
    for key, net in V3_FILES.items():
        path = root / f"content/protocols/v3/deployments/v3-{key}-deployments.mdx"
        for line in path.read_text().splitlines():
            name = re.match(r"\|\s*\[([^\]]+)\]", line)
            addr = ADDR.search(line)
            if name and addr and any(k in name.group(1) for k in UNI_KEEP) and not any(s in name.group(1) for s in UNI_SKIP):
                label = uni_label(name.group(1), "V3")
                out.append(entry(net, addr.group(1), label, "Uniswap", "Uniswap documentation", UNI + str(path.relative_to(root))))
    v4 = root / "content/protocols/v4/deployments.mdx"
    net = None
    for line in v4.read_text().splitlines():
        head = re.match(r"###\s+.+:\s*(\d+)\s*$", line)
        if head:
            net = CHAIN_TO_NETWORK.get(int(head.group(1)))
            continue
        if line.startswith("## ") and "Mainnet" not in line:
            net = None  # testnet sections
        name = re.match(r"\|\s*\[([^\]]+)\]", line)
        addr = ADDR.search(line) or re.search(r"\[`(0x[0-9a-fA-F]{40})`\]", line)
        if net and name and addr and any(k in name.group(1) for k in UNI_KEEP) and not any(s in name.group(1) for s in UNI_SKIP):
            label = uni_label(name.group(1), "V4")
            out.append(entry(net, addr.group(1), label, "Uniswap", "Uniswap documentation", UNI + str(v4.relative_to(root))))
    return out


def aave(root: Path):
    out = []
    for stem, net in AAVE_FILES.items():
        path = root / "src" / f"{stem}.sol"
        if not path.exists():
            continue
        text = path.read_text()
        version = "V2" if stem.startswith("AaveV2") else "V3"
        for const, label in (("POOL", f"Aave {version} Pool"), ("WETH_GATEWAY", f"Aave {version} WrappedTokenGateway")):
            m = re.search(rf"constant {const} =\s*(?:\w+\()?(0x[0-9a-fA-F]{{40}})", text)
            if m:
                out.append(entry(net, m.group(1), label, "Aave", "Aave address book (BGD Labs)", AAVE + f"src/{stem}.sol"))
    return out


def balancer(root: Path):
    out = []
    for stem, net in BAL_FILES.items():
        path = root / "addresses" / f"{stem}.json"
        if not path.exists():
            continue
        for task, info in json.loads(path.read_text()).items():
            if info.get("status") != "ACTIVE":
                continue
            version = "V3" if "-v3-" in task else "V2"
            for c in info.get("contracts", []):
                if c["name"] in BAL_KEEP and (version == "V3" or c["name"] == "Vault"):
                    out.append(entry(net, c["address"], f"Balancer {version} {c['name']}", "Balancer",
                                     "Balancer deployments registry", BAL + f"addresses/{stem}.json"))
    return out


def main(uni: str, aav: str, bal: str) -> None:
    entries, seen = [], set()
    for e in uniswap(Path(uni)) + aave(Path(aav)) + balancer(Path(bal)):
        key = (e["network"], e["address"].lower())  # one label per contract; the first source listing it wins
        if e["network"] in EVM_CONFIG and key not in seen:
            seen.add(key)
            entries.append(e)
    entries.sort(key=lambda e: (e["entity"], e["network"], e["label"]))
    pack = {"pack": "official-defi-contracts", "version": date.today().isoformat(),
            "description": "DeFi protocol contracts copied from each protocol's own published deployment list "
                           "(Uniswap docs, Aave address book, Balancer deployments). Each entry links the exact file.",
            "entries": entries}
    dest = Path(__file__).resolve().parents[1] / "app/intel/label_packs/official_defi.json"
    dest.write_text(json.dumps(pack, indent=1) + "\n")
    print(f"{len(entries)} entries -> {dest}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
