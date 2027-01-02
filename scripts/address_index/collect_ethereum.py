"""Step 1: read every contract creation in the AWS Public Blockchain Data (MIT licence) and keep address key, code and block.

Runs on a workstation or in CI, never in the web application. Needs pyarrow and numpy. Resumes: a finished day is not read again.

    python collect_ethereum.py WORKDIR [--workers 2]
"""
import argparse
import hashlib
import json
import pickle
import re
import struct
import time
import urllib.parse
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from address_key import from_hex, keys
from contract_kinds import kind_of

BASE = "https://aws-public-blockchain.s3.us-east-2.amazonaws.com/"
PREFIX = "v1.0/eth/contracts/"
ROW = np.dtype([("key", "<u8"), ("code", "<u8"), ("block", "<u4")])
SEEN: dict = {}


def listing(prefix: str) -> list[tuple[str, int, str]]:
    out, token = [], None
    while True:
        url = BASE + "?list-type=2&prefix=" + prefix + ("&continuation-token=" + urllib.parse.quote(token, safe="") if token else "")
        text = urllib.request.urlopen(url, timeout=60).read().decode()
        out += [(k, int(z), e.strip("&quot;")) for k, e, z in re.findall(r"<Key>([^<]+)</Key>.*?<ETag>([^<]+)</ETag>.*?<Size>(\d+)</Size>", text, re.S)]
        more = re.search(r"<NextContinuationToken>([^<]+)", text)
        if not more:
            return [x for x in out if x[0].endswith(".parquet")]
        token = more.group(1)


def fetch(key: str, size: int) -> bytes:
    for attempt in range(5):
        try:
            data = urllib.request.urlopen(BASE + urllib.parse.quote(key), timeout=120).read()
            if len(data) == size:
                return data
            error = ValueError(f"{key}: {len(data)} of {size} bytes")
        except OSError as exc:
            error = exc
        time.sleep(2 ** attempt)
    raise error


def read_day(data: bytes):
    table = pq.ParquetFile(pa.BufferReader(data), read_dictionary=["bytecode"]).read(columns=["address", "bytecode", "block_number"])
    rows, codes, bad = [], {}, 0
    for batch in table.to_batches():
        addresses = batch.column(0)
        text = addresses.to_pylist()
        good = np.fromiter((a is not None and len(a) == 42 for a in text), bool, len(text))
        bad += int((~good).sum())
        column = batch.column(1)
        names = []
        for value in column.dictionary.to_pylist():
            code = bytes.fromhex((value or "0x")[2:])
            digest = hashlib.sha256(code).digest()
            short = struct.unpack("<Q", digest[:8])[0]
            if short not in SEEN:
                kind, target = kind_of(code)
                SEEN[short] = codes[short] = (digest.hex(), kind, target, len(code))
            names.append(short)
        empty = struct.unpack("<Q", hashlib.sha256(b"").digest()[:8])[0]
        if empty not in SEEN:
            SEEN[empty] = codes[empty] = (hashlib.sha256(b"").hexdigest(), *kind_of(b""), 0)
        names.append(empty)
        index = column.indices.fill_null(len(names) - 1).to_numpy(zero_copy_only=False).astype(np.int64)
        out = np.empty(int(good.sum()), ROW)
        out["key"] = keys(from_hex([a.encode() for a, ok in zip(text, good) if ok])) if len(out) else 0
        out["code"] = np.array(names, dtype=np.uint64)[index][good]
        out["block"] = batch.column(2).to_numpy(zero_copy_only=False)[good]
        rows.append(out)
    return (np.concatenate(rows) if rows else np.empty(0, ROW)), codes, bad


def work(args):
    folder, number, files = args
    folder = Path(folder)
    with ThreadPoolExecutor(6) as pool:
        parts, codes, bad, read = [], {}, 0, 0
        for (key, size, _), data in zip(files, pool.map(lambda f: fetch(f[0], f[1]), files)):
            rows, new, wrong = read_day(data)
            parts.append(rows); codes.update(new); bad += wrong; read += size
    data = np.concatenate(parts)
    np.save(folder / f"part-{number:05d}.tmp.npy", data)
    (folder / f"part-{number:05d}.codes").write_bytes(pickle.dumps(codes))
    (folder / f"part-{number:05d}.tmp.npy").rename(folder / f"part-{number:05d}.npy")
    return number, len(data), bad, read


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir", type=Path)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--batch", type=int, default=24)
    o = ap.parse_args()
    o.workdir.mkdir(parents=True, exist_ok=True)
    plan = o.workdir / "files.json"
    if not plan.exists():
        plan.write_text(json.dumps(listing(PREFIX)))
    files = json.loads(plan.read_text())
    jobs = [(str(o.workdir), i, files[i * o.batch:(i + 1) * o.batch]) for i in range((len(files) + o.batch - 1) // o.batch)]
    todo = [j for j in jobs if not (o.workdir / f"part-{j[1]:05d}.npy").exists()]
    print(f"{len(files)} files, {sum(f[1] for f in files) / 1e9:.1f} GB, {len(jobs)} batches, {len(todo)} left", flush=True)
    start = time.time(); rows = bad = read = done = 0
    with ProcessPoolExecutor(o.workers) as pool:
        for job in as_completed([pool.submit(work, j) for j in todo]):
            _, n, wrong, size = job.result(); rows += n; bad += wrong; read += size; done += 1
            if done % 10 == 0 or done == len(todo):
                print(f"{done}/{len(todo)} batches, {rows:,} rows, {bad} rejected, {read / 1e9:.1f} GB, {time.time() - start:.0f} s", flush=True)


if __name__ == "__main__":
    main()
