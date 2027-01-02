"""Step 1 for TON: the last known code of every account in the AWS Public Blockchain Data (kept by the TON project). Reads three columns of each file by range
request, not the whole file. Same output as collect_ethereum.py. Needs pyarrow, numpy and urllib3.

    python collect_ton.py WORKDIR [--workers 2]
"""
import argparse
import base64
import hashlib
import json
import pickle
import struct
import time
import urllib.parse
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import urllib3

from address_key import keys

BASE = "https://aws-public-blockchain.s3.us-east-2.amazonaws.com/"
PREFIX = "v1.1/ton/account_states/"
ROW = np.dtype([("key", "<u8"), ("code", "<u8"), ("block", "<u4")])      # block holds the time of the state, in seconds
COLUMNS = ["account", "code_hash", "timestamp"]


def listing() -> dict:
    """Files of each day."""
    import re
    days, token = {}, None
    while True:
        url = BASE + "?list-type=2&prefix=" + PREFIX + ("&continuation-token=" + urllib.parse.quote(token, safe="") if token else "")
        text = urllib.request.urlopen(url, timeout=60).read().decode()
        for key, size in re.findall(r"<Key>([^<]+)</Key>.*?<Size>(\d+)</Size>", text, re.S):
            if "date=" in key and int(size):
                days.setdefault(key.split("date=")[1][:10], []).append([key, int(size)])
        more = re.search(r"<NextContinuationToken>([^<]+)", text)
        if not more:
            return days
        token = more.group(1)


_pool = None


def part_of(key: str, start: int, size: int) -> bytes:
    """One range of a file over connections that stay open."""
    global _pool
    if _pool is None:
        proxy = urllib.request.getproxies().get("https")
        options = {"num_pools": 2, "maxsize": 64, "timeout": urllib3.Timeout(connect=15, read=90)}
        _pool = urllib3.ProxyManager(proxy, **options) if proxy else urllib3.PoolManager(**options)
    for attempt in range(6):
        try:
            answer = _pool.request("GET", BASE + urllib.parse.quote(key), headers={"Range": f"bytes={start}-{start + size - 1}"}, retries=False)
            if answer.status == 206 and len(answer.data) == size:
                return answer.data
            error = ValueError(f"{key}: status {answer.status}, {len(answer.data)} of {size} bytes")
        except (urllib3.exceptions.HTTPError, OSError) as exc:
            error = exc
        time.sleep(2 ** attempt)
    raise error


class Ranges:
    """A file object over the column chunks that were fetched. Anything else that the reader asks for is fetched then."""
    closed = False

    def __init__(self, key, size, pieces):
        self.key, self.size, self.pieces, self.at = key, size, pieces, 0

    def read(self, n=-1):
        n = self.size - self.at if n < 0 else n
        for start, data in self.pieces:
            if start <= self.at and self.at + n <= start + len(data):
                out = data[self.at - start:self.at - start + n]
                self.at += n
                return out
        out = part_of(self.key, self.at, n) if n else b""
        self.at += n
        return out

    def seek(self, offset, whence=0):
        self.at = (0, self.at, self.size)[whence] + offset
        return self.at

    def tell(self): return self.at
    def close(self): pass
    def readable(self): return True
    def seekable(self): return True
    def writable(self): return False


def read_file(file) -> tuple[np.ndarray, dict]:
    key, size = file
    n = min(size, 1 << 15)
    tail = part_of(key, size - n, n)
    need = struct.unpack("<I", tail[-8:-4])[0] + 8
    if need > n:
        tail = part_of(key, size - need, need)
    meta = pq.read_metadata(pa.BufferReader(b"PAR1" + tail[-need:]))
    pieces = [(size - len(tail), tail)]
    for g in range(meta.num_row_groups):
        for c in range(meta.num_columns):
            column = meta.row_group(g).column(c)
            if column.path_in_schema in COLUMNS:
                start = min(x for x in (column.dictionary_page_offset, column.data_page_offset) if x)
                pieces.append((start, part_of(key, start, column.total_compressed_size)))
    table = pq.ParquetFile(pa.PythonFile(Ranges(key, size, pieces), "r"), metadata=meta, read_dictionary=["code_hash"]).read(columns=COLUMNS)
    rows, codes = [], {}
    for batch in table.to_batches():
        account = batch.column(0).cast(pa.large_string())
        start = np.frombuffer(account.buffers()[1], np.int64)[account.offset:account.offset + len(account) + 1]
        text = np.frombuffer(account.buffers()[2], np.uint8)
        good = (np.diff(start) == 66)                                     # "0:" and 64 hex digits; the masterchain (-1:) is left out
        begin = start[:-1][good]
        digits = text[begin[:, None] + np.arange(2, 42)]                  # the first 20 of the 32 bytes are enough for the key
        value = np.where(digits <= 57, digits - 48, (digits | 32) - 87).astype(np.uint8)
        names = []
        column = batch.column(1)
        for v in column.dictionary.to_pylist() + [None]:
            raw = base64.b64decode(v) if v else b""
            short = struct.unpack("<Q", hashlib.sha256(raw).digest()[:8])[0]
            codes[short] = raw.hex()
            names.append(short)
        index = column.indices.fill_null(len(names) - 1).to_numpy(zero_copy_only=False).astype(np.int64)[good]
        out = np.empty(len(begin), ROW)
        out["key"] = keys((value[:, 0::2] << 4) | value[:, 1::2])
        out["code"] = np.array(names, np.uint64)[index]
        out["block"] = batch.column(2).to_numpy(zero_copy_only=False)[good].astype(np.int64)
        rows.append(out)
    return (np.concatenate(rows) if rows else np.empty(0, ROW)), codes


def newest(rows: np.ndarray) -> np.ndarray:
    rows = rows[np.lexsort((rows["block"], rows["key"]))]
    last = np.ones(len(rows), bool)
    last[:-1] = rows["key"][1:] != rows["key"][:-1]
    return rows[last]


def work(args):
    folder, number, days = args
    folder, kept, codes, read = Path(folder), np.empty(0, ROW), {}, 0
    files = [f for day in days for f in day]
    with ThreadPoolExecutor(48) as pool:
        for i in range(0, len(files), 300):
            parts = []
            for rows, new in pool.map(read_file, files[i:i + 300]):
                parts.append(rows); codes.update(new); read += len(rows)
            kept = newest(np.concatenate([kept, *parts]))
    np.save(folder / f"part-{number:05d}.tmp.npy", kept)
    (folder / f"part-{number:05d}.codes").write_bytes(pickle.dumps(codes))
    (folder / f"part-{number:05d}.tmp.npy").rename(folder / f"part-{number:05d}.npy")
    return number, read, len(kept)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("workdir", type=Path); ap.add_argument("--workers", type=int, default=2); ap.add_argument("--until", default=str(date.today()))
    o = ap.parse_args()
    o.workdir.mkdir(parents=True, exist_ok=True)
    plan = o.workdir / "files.json"
    if not plan.exists():
        plan.write_text(json.dumps(listing()))
    days = json.loads(plan.read_text())
    groups, size = [[]], 0
    for day in sorted(d for d in days if d <= o.until):
        total = sum(z for _, z in days[day])
        if groups[-1] and (size + total > 6e10 or len(groups[-1]) >= 30):
            groups.append([]); size = 0
        groups[-1].append(days[day]); size += total
    todo = [(str(o.workdir), i, g) for i, g in enumerate(groups) if not (o.workdir / f"part-{i:05d}.npy").exists()]
    print(f"{len(days)} days, {len(groups)} groups, {len(todo)} left", flush=True)
    start = time.time(); read = kept = 0
    with ProcessPoolExecutor(o.workers) as pool:
        for job in as_completed([pool.submit(work, j) for j in todo]):
            number, a, b = job.result(); read += a; kept += b
            print(f"group {number}: {a:,} states, {b:,} accounts; together {read:,} and {kept:,}, {time.time() - start:.0f} s", flush=True)


if __name__ == "__main__":
    main()
