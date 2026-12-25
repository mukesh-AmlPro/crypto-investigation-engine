"""How well text in chat pictures is read (roadmap S8.20.02). Made-up chats, made-up addresses with valid checksums; no real person or wallet.

cd backend && NODE_PATH=<folder with playwright> PYTHONPATH=. python scripts/picture_text_benchmark.py --out ../docs/benchmarks/picture_text.json

The chats are drawn by the installed browser, read by the same files that an investigator's browser runs, and searched by the server's own code.
"""
import argparse
import difflib
import hashlib
import html
import json
import random
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

from app.chains.abi import keccak256
from app.chains.validation import BASE58, BECH32_CHARSET, _bech32_polymod, _dsha, b58encode

HERE = Path(__file__).resolve().parent
FONTS = ("Roboto", "Inter", "Open Sans", "Liberation Sans", "DejaVu Sans", "Source Sans 3", "Fira Sans", "Liberation Mono")
# name, width, height, device pixels per CSS pixel, text size
SIZES = (("phone 1080 x 2400", 360, 800, 3, 15), ("phone 780 x 1688", 390, 844, 2, 15), ("phone 1170 x 2532", 390, 844, 3, 16), ("desktop 1280 x 800", 1280, 800, 1, 14),
         ("desktop 2880 x 1800", 1440, 900, 2, 14), ("phone 720 x 1600", 360, 800, 2, 14))
# name, JPEG quality or None for PNG, scale
SAVED = (("PNG", None, 1), ("JPEG 80", 80, 1), ("JPEG 60", 60, 1), ("JPEG 75, scaled to 80%", 75, .8))
THEMES = {"green": ("#e5ddd5", "#ffffff", "#dcf8c6", "#111b21", "#667781", "#075e54"), "blue": ("#ffffff", "#e9e9eb", "#0b84fe", "#000000", "#8a8a8e", "#f6f6f6"),
          "green dark": ("#0b141a", "#202c33", "#005c4b", "#e9edef", "#8696a0", "#202c33"), "blue dark": ("#0e1621", "#182533", "#2b5278", "#f5f5f5", "#7d8e9e", "#17212b")}
CHECKED = ("Bitcoin 1", "Bitcoin 3", "Bitcoin bc1q", "Bitcoin bc1p", "Ethereum mixed case", "TRON")
UNCHECKED = ("Ethereum lower case", "Solana", "transaction hash", "transaction hash with 0x", "website")


def _bech32(version: int, program: bytes) -> str:
    bits = int.from_bytes(program, "big") << (-len(program) * 8 % 5)
    size = (len(program) * 8 + 4) // 5
    data = [version] + [bits >> 5 * (size - 1 - i) & 31 for i in range(size)]
    const = 1 if version == 0 else 0x2BC830A3
    poly = _bech32_polymod([3, 3, 0, 2, 3] + data + [0] * 6) ^ const
    return "bc1" + "".join(BECH32_CHARSET[d] for d in data + [poly >> 5 * (5 - i) & 31 for i in range(6)])


def value(kind: str, r: random.Random) -> str:
    if kind in ("Bitcoin 1", "Bitcoin 3", "TRON"):
        payload = {"Bitcoin 1": b"\x00", "Bitcoin 3": b"\x05", "TRON": b"\x41"}[kind] + r.randbytes(20)
        return b58encode(payload + _dsha(payload)[:4])
    if kind == "Bitcoin bc1q":
        return _bech32(0, r.randbytes(20))
    if kind == "Bitcoin bc1p":
        return _bech32(1, r.randbytes(32))
    if kind.startswith("Ethereum"):
        body = r.randbytes(20).hex()
        mark = keccak256(body.encode()).hex()
        return "0x" + (body if "lower" in kind else "".join(c.upper() if int(m, 16) >= 8 else c for c, m in zip(body, mark)))
    if kind == "Solana":
        while len(found := b58encode(r.randbytes(32))) != 44:
            pass
        return found
    if kind.startswith("transaction"):
        return ("0x" if "0x" in kind else "") + r.randbytes(32).hex()
    words = ("secure", "claim", "wallet", "release", "bonus", "trade", "office", "global", "invest", "coin")
    return f"https://{r.choice(words)}-{r.choice(words)}{r.choice(('', str(r.randint(2, 99))))}.example/{r.choice(('login', 'pay', 'claim', 'ref'))}/{r.randint(100, 9999)}"


SAY = {"Bitcoin": ("Send the Bitcoin here:\n{}", "You can pay with BTC to {} today", "{}"), "TRON": ("USDT on TRC20: {}", "{}", "Use this TRON wallet\n{}\nand send me a screenshot"),
       "Ethereum": ("My ETH address is {}", "{}", "Pay the release fee to {} and wait"), "Solana": ("SOL wallet: {}", "{}"), "transaction": ("I have paid, the hash is {}", "{}", "TxID:\n{}"),
       "website": ("Open {} after the payment", "Log in here: {}", "{}")}
TALK = ("Hello, are you there?", "Yes, I am here.", "Why can I not take my money out?", "The tax office holds it. You must pay the fee first.", "That is a lot of money.", "It is the last step, I promise.",
        "Can you send me the address again?", "I will do it this evening.", "Thank you. It takes 24 hours.", "Please hurry, the offer ends today at 18:00.", "How much was it, 0.15 or 0.51?", "Our support is open 24/7.")


def pictures(count: int, seed: int) -> list[dict]:
    r, out, checked, unchecked = random.Random(seed), [], 0, 0
    for i in range(count):
        size, saved, theme, font = SIZES[i % len(SIZES)], SAVED[(i // len(SIZES) + i) % len(SAVED)], list(THEMES)[(i // 2) % 4], FONTS[(i * 5 + i // 8) % len(FONTS)]
        truth = []
        for _ in range(3):
            truth.append({"kind": CHECKED[checked % len(CHECKED)], "value": value(CHECKED[checked % len(CHECKED)], r)})
            checked += 1
        for _ in range(2):
            truth.append({"kind": UNCHECKED[unchecked % len(UNCHECKED)], "value": value(UNCHECKED[unchecked % len(UNCHECKED)], r)})
            unchecked += 1
        r.shuffle(truth)
        said = r.sample(TALK, 6)
        lines = [x for pair in zip(said, [r.choice(SAY[t["kind"].split()[0]]).format(t["value"]) for t in truth] + [None]) for x in pair if x]
        back, left, right, ink, dim, top = THEMES[theme]
        own = "#ffffff" if theme == "blue" else ink
        minute = r.randint(0, 20)
        rows = "".join(f'<div class="m {"r" if (j + i) % 2 else ""}">{html.escape(x).replace(chr(10), "<br>")}<small>{9 + i % 12:02d}:{minute + j:02d}</small></div>' for j, x in enumerate(lines))
        width = "78%" if size[1] < 500 else "560px"
        side = "" if size[1] < 500 else '<div class="s"><p><b>Family</b><br>See you on Sunday</p><p><b>Support desk</b><br>typing…</p><p><b>Work</b><br>Meeting moved to 15:30</p></div>'
        page = (f'<!doctype html><meta charset="utf-8"><style>*{{box-sizing:border-box}}body{{margin:0;display:flex;min-height:100vh;font:{size[4]}px/1.35 "{font}",sans-serif;background:{back};color:{ink}}}'
                f'.s{{width:300px;background:{left};padding:10px 16px;border-right:1px solid {dim}}}.c{{flex:1;min-width:0}}.t{{background:{top};color:{"#fff" if theme != "blue" else "#000"};padding:12px 16px;font-weight:600}}'
                f'.m{{width:fit-content;max-width:{width};margin:6px 12px;padding:6px 10px;border-radius:10px;background:{left};overflow-wrap:anywhere}}.r{{margin-left:auto;background:{right};color:{own}}}'
                f'small{{font-size:11px;color:{dim if theme != "blue" else "inherit"};margin-left:8px}}</style>{side}<div class="c"><div class="t">Support desk</div>{rows}</div>')
        out.append({"id": i + 1, "size": size[0], "saved": saved[0], "theme": theme, "font": font, "html": page, "width": size[1], "height": size[2], "pixels": size[3], "quality": saved[1],
                    "scale": saved[2], "truth": truth})
    return out


def judge(truth: list[dict], got: dict) -> list[tuple[str, str]]:
    """(kind, outcome) for each made-up address, and ("extra", ...) for anything offered that the picture does not contain."""
    real, out = {t["value"] for t in truth}, []
    by_value = {c["reference"]: c for c in got["candidates"] if c["kind"] != "website"}
    sites = {c["reference"]: c for c in got["candidates"] if c["kind"] == "website"}
    like = lambda a, b: difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()  # noqa: E731
    for t in truth:
        value, kind = t["value"], t["kind"]
        if kind == "website":
            name = value.split("/")[2]
            near = max(sites.values(), key=lambda c: like(c["reference"], name), default=None)
            out.append((kind, "exact" if name in sites else "wrong, two readings shown" if near and name in near["other_readings"] else "wrong, not marked" if near and like(near["reference"], name) > .6 else "not found"))
            continue
        if hit := by_value.get(value):
            out.append((kind, "right spelling suggested" if hit["read_as"] else "exact"))
            continue
        near = max(by_value.values(), key=lambda c: like(c["reference"], value), default=None)
        if near and near["reference"] not in real and like(near["reference"], value) > .6:
            out.append((kind, "wrong, passed the checksum" if near["checksum"] == "valid" and not near["read_as"] else "wrong spelling suggested" if near["read_as"] else
                        "wrong, two readings shown" if near["other_readings"] else "wrong, not marked"))
        else:
            out.append((kind, "refused" if any(max(like(r, value), like(r[:len(value)], value)) > .5 for u in got["unclear"] for r in u["readings"]) else "not found"))
    return out + [("extra", c["kind"]) for v, c in by_value.items() if v not in real and all(like(v, t["value"]) <= .6 for t in truth)]


def main() -> None:
    from app.picture_text import Piece, check
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path)
    p.add_argument("--count", type=int, default=48)
    p.add_argument("--seed", type=int, default=424242)
    p.add_argument("--read", type=Path, nargs="*", help="files that browser_picture_text.cjs wrote; without them the pictures are read now")
    p.add_argument("--show", action="store_true", help="print each address that was not read exactly")
    a = p.parse_args()
    work = pictures(a.count, a.seed)
    if a.read:
        parts = [json.loads(f.read_text()) for f in a.read]
    else:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "work.json").write_text(json.dumps(work))
            subprocess.run(["node", str(HERE / "browser_picture_text.cjs"), f"{folder}/work.json", f"{folder}/out.json"], check=True)
            parts = [json.loads((Path(folder) / "out.json").read_text())]
    read = {x["id"]: x for part in parts for x in part["pictures"]}
    kinds, checked, unchecked, groups, extra, server_ms = {}, Counter(), Counter(), {}, 0, []
    for w in work:
        r = read[w["id"]]
        lines = [" ".join(x["text"] for x in line["words"]) for line in r["lines"]]
        runs = [[Piece(line=q["line"], readings=r["lines"][q["line"]]["words"][q["word"]].get("readings") or [r["lines"][q["line"]]["words"][q["word"]]["text"]]) for q in run] for run in r["runs"]]
        started = time.perf_counter()
        got = check(lines, runs)
        server_ms.append(round((time.perf_counter() - started) * 1000))
        for kind, outcome in judge(w["truth"], got):
            if kind == "extra":
                extra += 1
                continue
            kinds.setdefault(kind, Counter())[outcome] += 1
            (checked if kind in CHECKED else unchecked)[outcome] += 1
            if kind in CHECKED:
                for g in (w["size"], w["saved"], w["theme"], w["font"]):
                    groups.setdefault(g, Counter())[outcome] += 1
        if a.show:
            print(w["id"], w["font"], w["size"], w["saved"], w["theme"], f"{r['ms']} ms, server {server_ms[-1]} ms")
            for t, (kind, outcome) in zip(w["truth"], judge(w["truth"], got)):
                if outcome != "exact":
                    print("   ", outcome, "|", kind, t["value"])
            for u in got["unclear"]:
                print("    unclear", u["readings"])
    files = [Path(__file__).resolve().parents[2] / "frontend" / "vendor" / "tesseract" / n for n in ("tesseract-core.asm.js", "eng-no-words.traineddata")]
    times = sorted(x["ms"] for x in read.values())
    result = {"pictures": len(work), "seed": a.seed, "browser": parts[0]["browser"], "program": next(iter(read.values()))["version"],
              "files": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}, "refused_by_security_policy": sum(len(x["refused"]) for x in parts),
              "with_checksum": {"addresses": sum(checked.values()), **dict(checked.most_common())}, "without_checksum": {"codes": sum(unchecked.values()), **dict(unchecked.most_common())},
              "offered_but_not_in_the_picture": extra, "by_kind": {k: dict(v.most_common()) for k, v in kinds.items()}, "with_checksum_by_group": {k: dict(v.most_common()) for k, v in groups.items()},
              "seconds_per_picture": {"half": round(times[len(times) // 2] / 1000, 1), "slowest": round(times[-1] / 1000, 1)}, "memory_mb": max(x["heap"] for x in read.values()) >> 20,
              "server_ms": {"half": sorted(server_ms)[len(server_ms) // 2], "slowest": max(server_ms)}}
    print(json.dumps({k: result[k] for k in ("with_checksum", "without_checksum", "offered_but_not_in_the_picture", "by_kind", "seconds_per_picture", "server_ms")}, indent=1))
    if a.out:
        a.out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
