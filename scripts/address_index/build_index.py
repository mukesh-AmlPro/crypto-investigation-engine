"""Step 2: turn the collected rows into one compact index file, about 3 to 4 bytes for an address with its contract type (roadmap S13.12).

    python build_index.py WORKDIR OUTPUT --network ethereum --source "…" --licence "…" --as-of 2027-01-01

File: magic, length of the header, JSON header, one record of 72 bytes for each program, their order in the Huffman code, bucket offsets (uint32 each), blocks.
The top BUCKET_BITS of a 48-bit key choose the block. A block holds the number of its records, the sorted rest of the keys as Rice-coded gaps, and the
Huffman-coded number of the program for each. backend/app/address_index.py reads it piece by piece, so nothing of it stays in memory.
"""
import argparse
import hashlib
import heapq
import json
import pickle
import struct
import time
from pathlib import Path

import numpy as np

from address_key import from_hex, keys
from contract_kinds import KINDS

MAGIC = b"AMLAIX1\n"
KEY_BITS = 48
PARTS = 16
PROGRAM = struct.Struct("<32s20sIIIIBBBx")            # hash, address that a clone runs, size, addresses, first and last block, kind, kind it runs, flags
ROW = np.dtype([("key", "<u8"), ("code", "<u8"), ("block", "<u4")])


def partition(folder: Path) -> tuple[list[np.ndarray], dict, int]:
    """Sorted, one row for each address (its latest creation), in PARTS files by the top bits of the key. The collected parts are deleted when that is done."""
    done = folder / "sorted.json"
    if done.exists():
        codes = {}
        for path in folder.glob("part-?????.codes"):
            codes.update(pickle.loads(path.read_bytes()))
        return [folder / f"sorted-{i:02d}.npy" for i in range(PARTS)], codes, json.loads(done.read_text())["rows_read"]
    codes, raw, files = {}, 0, [open(folder / f"split-{i:02d}.bin", "wb") for i in range(PARTS)]
    for path in sorted(folder.glob("part-?????.npy")):
        rows = np.load(path)
        raw += len(rows)
        codes.update(pickle.loads(path.with_suffix(".codes").read_bytes()))
        top = (rows["key"] >> np.uint64(KEY_BITS - 4)).astype(np.int64)
        for i in range(PARTS):
            rows[top == i].tofile(files[i])
        path.unlink()
    for f in files:
        f.close()
    out = []
    for i in range(PARTS):
        path = folder / f"split-{i:02d}.bin"
        rows = np.fromfile(path, ROW)
        order = np.lexsort((rows["block"], rows["key"]))
        rows = rows[order]
        last = np.ones(len(rows), bool)
        last[:-1] = rows["key"][1:] != rows["key"][:-1]
        np.save(folder / f"sorted-{i:02d}.npy", rows[last])
        out.append(folder / f"sorted-{i:02d}.npy")
        path.unlink()
    done.write_text(json.dumps({"rows_read": raw}))
    return out, codes, raw


def totals(parts) -> dict:
    """For each code: how many addresses hold it, first and last block."""
    out: dict = {}
    for path in parts:
        rows = np.load(path)
        order = np.argsort(rows["code"], kind="stable")
        code, block = rows["code"][order], rows["block"][order]
        start = np.flatnonzero(np.r_[True, code[1:] != code[:-1]]) if len(code) else np.empty(0, int)
        for c, n, lo, hi in zip(code[start].tolist(), np.diff(np.r_[start, len(code)]).tolist(), np.minimum.reduceat(block, start).tolist(), np.maximum.reduceat(block, start).tolist()):
            old = out.get(c)
            out[c] = (n, lo, hi) if old is None else (old[0] + n, min(old[1], lo), max(old[2], hi))
    return out


def find(parts, wanted: list[str]) -> dict:
    """The code of given addresses, to see what a clone runs."""
    if not wanted:
        return {}
    k = keys(from_hex([w.encode() for w in wanted]))
    out = {}
    for i, path in enumerate(parts):
        mine = np.flatnonzero((k >> np.uint64(KEY_BITS - 4)) == i)
        rows = np.load(path, mmap_mode="r")
        where = np.searchsorted(rows["key"], k[mine])
        for j, w in zip(mine.tolist(), where.tolist()):
            if w < len(rows) and rows["key"][w] == k[j]:
                out[wanted[j]] = int(rows["code"][w])
    return out


def huffman(counts: list[int]) -> list[int]:
    """Code lengths, at most 24 bits."""
    while True:
        heap = [(n, i, None) for i, n in enumerate(counts)]
        heapq.heapify(heap)
        serial, parent = len(counts), {}
        while len(heap) > 1:
            a, b = heapq.heappop(heap), heapq.heappop(heap)
            parent[a[1]] = parent[b[1]] = serial
            heapq.heappush(heap, (a[0] + b[0], serial, None))
            serial += 1
        root, depth = heap[0][1], {}
        depth[root] = 0
        for node in range(serial - 1, -1, -1):
            if node != root:
                depth[node] = depth[parent[node]] + 1
        lengths = [max(1, depth[i]) for i in range(len(counts))]
        if max(lengths) <= 24:
            return lengths
        counts = [n // 2 + 1 for n in counts]


def canonical(lengths: list[int]) -> tuple[np.ndarray, list[int], list[list[int]]]:
    """Canonical code: words by length, then by number. Also the order, and for each length its first word, first place in the order and number of words."""
    out, code, before, groups = np.zeros(len(lengths), np.uint32), 0, 0, []
    order = sorted(range(len(lengths)), key=lambda x: (lengths[x], x))
    for place, i in enumerate(order):
        code <<= lengths[i] - before
        if lengths[i] != before:
            groups.append([lengths[i], code, place, 0])
        groups[-1][3] += 1
        out[i], before = code, lengths[i]
        code += 1
    return out, order, groups


def encode(key: np.ndarray, number: np.ndarray, bucket_bits: int, rice: int, lengths: np.ndarray, words: np.ndarray, first: int, buckets: int):
    """Blocks of the buckets first … first+buckets-1, and the size of each."""
    if not len(key):
        return b"", np.zeros(buckets, np.int64)
    rest_bits = KEY_BITS - bucket_bits
    bucket = (key >> np.uint64(rest_bits)).astype(np.int64) - first
    rest = (key & np.uint64((1 << rest_bits) - 1)).astype(np.int64)
    gap = rest.copy()
    same = np.zeros(len(key), bool)
    same[1:] = bucket[1:] == bucket[:-1]
    gap[1:][same[1:]] = rest[1:][same[1:]] - rest[:-1][same[1:]] - 1
    quotient = gap >> rice
    key_len, id_len = quotient + 1 + rice, lengths[number]
    count = np.bincount(bucket, minlength=buckets)
    if count.max(initial=0) > 65535:
        raise ValueError("a bucket is too large")
    key_total = np.bincount(bucket, key_len, buckets).astype(np.int64)
    id_total = np.bincount(bucket, id_len, buckets).astype(np.int64)
    size = 2 + (key_total + id_total + 7) // 8
    size[count == 0] = 0
    begin = np.r_[0, np.cumsum(size)]
    firsts = np.r_[0, np.cumsum(count)][:-1]
    before_key, before_id = np.cumsum(key_len) - key_len, np.cumsum(id_len) - id_len
    safe = np.minimum(firsts, max(0, len(key) - 1))
    origin = begin[:-1] * 8 + 16
    at = origin[bucket] + before_key - before_key[safe][bucket]
    at_id = origin[bucket] + key_total[bucket] + before_id - before_id[safe][bucket]
    bits = np.zeros(int(begin[-1]) * 8, np.uint8)
    full = np.flatnonzero(count)
    for j in range(16):
        bits[begin[:-1][full] * 8 + j] = (count[full] >> (15 - j)) & 1
    at = at + quotient
    bits[at] = 1
    low = gap & ((1 << rice) - 1)
    for j in range(rice):
        bits[at + 1 + j] = (low >> (rice - 1 - j)) & 1
    word = words[number].astype(np.int64)
    for j in range(int(id_len.max(initial=0))):
        some = id_len > j
        bits[at_id[some] + j] = (word[some] >> (id_len[some] - 1 - j)) & 1
    return np.packbits(bits).tobytes(), size


def build(folder: Path, output: Path, network: str, source: dict, as_of: str, most: int = 60000, kinds_of=KINDS, program_hash: str = "sha256") -> dict:
    t = time.time()
    parts, codes, raw = partition(folder)
    count = totals(parts)
    unique = sum(n for n, _, _ in count.values())
    print(f"{raw:,} rows, {unique:,} addresses, {len(count):,} programs, {time.time() - t:.0f} s", flush=True)
    clones = {c: codes[c][2] for c in count if codes[c][2]}
    runs, step = {}, find(parts, sorted(set(clones.values())))
    for c, target in clones.items():
        seen = 0
        code = step.get(target)
        while code in clones and seen < 4:                              # a clone of a clone
            code, seen = step.get(clones[code]), seen + 1
        runs[c] = codes[code][1] if code is not None else None
    ranked = sorted(count, key=lambda c: (-count[c][0], c))
    named = [c for c in ranked[:most] if count[c][0] >= 3]
    rare: dict = {}
    for c in ranked[len(named):]:
        rare.setdefault((codes[c][1], runs.get(c)), [0, 0]); r = rare[(codes[c][1], runs.get(c))]
        r[0] += count[c][0]; r[1] += 1
    groups = sorted(rare, key=lambda x: (x[0], -1 if x[1] is None else x[1]))
    table = [{"kind": k, "runs_kind": r, "addresses": rare[(k, r)][0], "programs": rare[(k, r)][1]} for k, r in groups]
    table += [{"kind": codes[c][1], "runs_kind": runs.get(c), "addresses": count[c][0], "sha256": codes[c][0], "bytes": codes[c][3], "runs": codes[c][2],
               "blocks": [count[c][1], count[c][2]]} for c in named]
    of = {c: len(groups) + i for i, c in enumerate(named)}
    of.update({c: groups.index((codes[c][1], runs.get(c))) for c in ranked[len(named):]})
    known = np.array(sorted(of), dtype=np.uint64)
    numbers = np.array([of[int(c)] for c in known], dtype=np.int64)
    lengths = huffman([x["addresses"] for x in table])
    (words, order, groups_of), length = canonical(lengths), np.array(lengths, dtype=np.int64)
    bucket_bits = max(4, min(24, int(np.log2(max(unique, 1) / 96)) if unique > 96 else 4))
    mean_gap = (1 << (KEY_BITS - bucket_bits)) / max(1, unique / (1 << bucket_bits))
    rice = max(0, int(np.log2(mean_gap * 0.69)) if mean_gap > 2 else 0)
    body, sizes = output.with_suffix(".body"), []
    with open(body, "wb") as f:
        for i, path in enumerate(parts):
            rows = np.load(path)
            number = numbers[np.searchsorted(known, rows["code"])]
            per, base = 1 << (bucket_bits - 4), i << (bucket_bits - 4)
            slices = max(1, per // 8)
            for s in range(0, per, slices):
                lo, hi = (np.searchsorted(rows["key"], np.uint64((base + x) << (KEY_BITS - bucket_bits))) for x in (s, s + slices))
                data, size = encode(rows["key"][lo:hi], number[lo:hi], bucket_bits, rice, length, words, base + s, slices)
                f.write(data); sizes.append(size)
    offsets = np.r_[0, np.cumsum(np.concatenate(sizes))]
    if offsets[-1] >= 1 << 32:
        raise ValueError("the blocks need more than 4 GB; split the network into two files")
    kinds: dict = {}
    for x in table:
        k = kinds.setdefault(x["kind"], {"kind": x["kind"], "addresses": 0}); k["addresses"] += x["addresses"]
    header = {"version": 1, "network": network, "records": unique, "rows_read": raw, "programs": len(count), "programs_listed": len(table), "key_bits": KEY_BITS,
              "bucket_bits": bucket_bits, "rice": rice, "as_of": as_of, "source": source, "program_hash": program_hash, "words": groups_of,
              "kinds": [{"id": i, "name": n, "meaning": m, "addresses": kinds.get(i, {}).get("addresses", 0)} for i, n, m in kinds_of]}
    packed = json.dumps(header, separators=(",", ":")).encode()
    none = lambda x: 255 if x is None else x  # noqa: E731
    with open(output, "wb") as f:
        f.write(MAGIC + struct.pack("<I", len(packed)) + packed)
        for x in table:
            f.write(PROGRAM.pack(bytes.fromhex(x.get("sha256") or "00" * 32), bytes.fromhex((x.get("runs") or "0x" + "00" * 20)[2:]), x.get("bytes") or 0, x["addresses"],
                                 *(x.get("blocks") or (0, 0)), x["kind"], none(x["runs_kind"]), (1 if x.get("sha256") else 0) | (2 if x.get("runs") else 0)))
        f.write(np.array(order, "<u4").tobytes() + offsets.astype("<u4").tobytes())
        with open(body, "rb") as b:
            while chunk := b.read(1 << 24):
                f.write(chunk)
    body.unlink()
    digest = hashlib.sha256()
    with open(output, "rb") as f:
        while chunk := f.read(1 << 24):
            digest.update(chunk)
    manifest = {"file": output.name, "sha256": digest.hexdigest(), "bytes": output.stat().st_size, "network": network, "records": unique, "as_of": as_of, "source": source}
    output.with_suffix(".json").write_text(json.dumps(manifest, indent=1))
    print(json.dumps(manifest), f"\n{len(table):,} programs listed, {manifest['bytes'] / unique:.2f} bytes per address, {time.time() - t:.0f} s", flush=True)
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir", type=Path); ap.add_argument("output", type=Path)
    ap.add_argument("--network", required=True); ap.add_argument("--as-of", required=True)
    ap.add_argument("--source-name", required=True); ap.add_argument("--source-url", required=True)
    ap.add_argument("--licence", required=True); ap.add_argument("--licence-url", required=True)
    o = ap.parse_args()
    build(o.workdir, o.output, o.network, {"name": o.source_name, "url": o.source_url, "licence": o.licence, "licence_url": o.licence_url}, o.as_of)
