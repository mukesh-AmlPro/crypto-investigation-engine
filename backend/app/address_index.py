"""Compact index of addresses with a contract type, read from a file beside the database (roadmap S13.12, master order Part A).

The file is built by scripts/address_index from open blockchain data and holds about 3 to 4 bytes for an address, so a hundred million addresses need no larger
volume. It can always be built again, so it is kept outside the database and its backups. It holds technical facts about code only: never an owner, a risk or a name.

An address is filed under a 48-bit key. Two addresses can share a key (about one unknown address in millions would be taken for a known one), so a result that matters is
confirmed against the live code with the fingerprint of the program.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import struct
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

log = logging.getLogger(__name__)
MAGIC = b"AMLAIX1\n"
MASK = (1 << 64) - 1
PROGRAM = struct.Struct("<32s20sIIIIBBBx")   # as in scripts/address_index/build_index.py
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}\Z")
LIMITS = ("This is the type of the code, read from the code itself. It does not name an owner and does not say that a token, pool or wallet is genuine or safe. "
          "A contract can have been destroyed or replaced after the date of the data.")
HOSTS = ("https://github.com/", "https://release-assets.githubusercontent.com/")   # the file host and where it sends a download
MAX_MB = 1200          # of all files together, on the temporary disk of the server and not on the paid volume
SPARE = 200_000_000    # stays free beside a download
RETRY = (60, 600, 3600)
LATER = 6 * 3600       # when the quick tries failed, for example because the release does not exist yet
SWEPT = "An address that is in no list can be a wallet, a contract that is newer than the data, or one that the source left out."

TITLES = {"contract": "Contract", "empty": "No code left", "gas-storage": "Gas storage stub", "clone": "Clone contract", "upgradeable-proxy": "Upgradeable contract",
          "safe-wallet": "Safe wallet", "multisig-wallet": "Multi-signature wallet", "smart-account": "Smart account", "deposit-forwarder": "Deposit contract",
          "fungible-token": "Token contract", "nft": "NFT contract", "liquidity-pool": "Trading pool", "vault": "Shared vault", "timelock": "Timelock"}


def folder() -> Path:
    return Path(os.getenv("AMLPRO_ADDRESS_INDEX_DIR") or Path(tempfile.gettempdir()) / "amlpro-address-index")


def _mix(x: int) -> int:
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & MASK
    x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & MASK
    return x ^ (x >> 31)


def key_of(address: str) -> int:
    """The same 48 bits as scripts/address_index/address_key.py."""
    raw = int(address[2:], 16)
    a, b, c = raw >> 96, (raw >> 32) & MASK, raw & 0xFFFFFFFF
    return _mix(a ^ _mix(b ^ _mix((c + 0x9E3779B97F4A7C15) & MASK))) >> 16


class Index:
    """One network. Only the short header is kept in memory; a lookup reads one block of a few hundred bytes and one record of its program."""

    def __init__(self, path: Path):
        self.path, self.file = path, open(path, "rb")
        try:
            self._head()
        except BaseException:
            self.file.close()
            raise

    def _head(self) -> None:
        if self.file.read(8) != MAGIC:
            raise ValueError("not an address index")
        size = struct.unpack("<I", self.file.read(4))[0]
        head = json.loads(self.file.read(size))
        if head.get("version") != 1:
            raise ValueError("unknown version of the address index")
        self.network, self.records, self.as_of, self.source, self.programs = head["network"], head["records"], head["as_of"], head["source"], head["programs"]
        self.kinds = {k["id"]: k for k in head["kinds"]}
        self.words, self.program_hash = head["words"], head["program_hash"]
        self.bucket_bits, self.rice, self.key_bits = head["bucket_bits"], head["rice"], head["key_bits"]
        self.programs_at = 12 + size
        self.order_at = self.programs_at + PROGRAM.size * head["programs_listed"]
        self.offsets_at = self.order_at + 4 * head["programs_listed"]
        self.blocks_at = self.offsets_at + 4 * ((1 << self.bucket_bits) + 1)
        end = struct.unpack("<I", self._read(self.blocks_at - 4, 4))[0]
        if self.path.stat().st_size != self.blocks_at + end:
            raise ValueError("the address index is cut off")

    def _read(self, at: int, size: int) -> bytes:
        data = os.pread(self.file.fileno(), size, at)
        if len(data) != size:
            raise ValueError("the address index is cut off")
        return data

    def _place(self, address: str) -> tuple[str, int, int] | None:
        """The block of the address as a string of bits, where the numbers of the programs begin, and its place in the block."""
        rest_bits = self.key_bits - self.bucket_bits
        bucket, rest = divmod(key_of(address), 1 << rest_bits)
        start, end = struct.unpack("<II", self._read(self.offsets_at + 4 * bucket, 8))
        if start == end:
            return None
        block = self._read(self.blocks_at + start, end - start)
        count, bits = int.from_bytes(block[:2], "big"), bin(int.from_bytes(b"\1" + block[2:], "big"))[3:]
        at, value, found = 0, -1, None
        for i in range(count):
            one = bits.index("1", at)
            value += 1 + ((one - at) << self.rice) + (int(bits[one + 1:one + 1 + self.rice], 2) if self.rice else 0)
            at = one + 1 + self.rice
            if value == rest:
                found = i
        return None if found is None else (bits, at, found)

    def has(self, address: str) -> bool:
        return self._place(address) is not None

    def _number(self, address: str) -> int | None:
        place = self._place(address)
        if place is None:
            return None
        bits, at, found = place
        for _ in range(found + 1):
            for length, first, start, many in self.words:
                offset = int(bits[at:at + length], 2) - first
                if offset < many:
                    at += length
                    break
            else:
                raise ValueError("the address index is damaged")
        return struct.unpack("<I", self._read(self.order_at + 4 * (start + offset), 4))[0]

    def find(self, address: str) -> dict | None:
        number = self._number(address) if ADDRESS.match(address or "") else None
        if number is None:
            return None
        digest_, target, size, many, first, last, kind, runs, flags = PROGRAM.unpack(self._read(self.programs_at + PROGRAM.size * number, PROGRAM.size))
        kind, runs = self.kinds[kind], self.kinds.get(runs)
        listed = bool(flags & 1)
        told = runs if kind["name"] == "clone" and runs and runs["name"] != "contract" else kind
        return {"network": self.network, "address": address.lower(), "title": TITLES.get(told["name"], "Contract"), "kind": kind["name"], "meaning": kind["meaning"], "runs": "0x" + target.hex() if flags & 2 else None,
                "runs_kind": runs["name"] if runs else None, "runs_meaning": runs["meaning"] if runs else None,
                "same_program": many if listed else None, "program_sha256": digest_.hex() if listed else None, "program_bytes": size if listed else None,
                "program_blocks": [first, last] if listed else None, "as_of": self.as_of, "source": self.source, "basis": "Verified technical classification", "limits": LIMITS}

    def summary(self) -> dict:
        return {"network": self.network, "addresses": self.records, "programs": self.programs, "as_of": self.as_of, "source": self.source,
                "file_bytes": self.path.stat().st_size, "bytes_per_address": round(self.path.stat().st_size / max(1, self.records), 2),
                "kinds": sorted(({"kind": k["name"], "meaning": k["meaning"], "addresses": k["addresses"]} for k in self.kinds.values() if k["addresses"]), key=lambda k: -k["addresses"])}


_open: dict[str, Index] = {}
_lock = threading.Lock()


def load() -> dict[str, Index]:
    """Open every index in the folder that is not open yet. A damaged file is left out and reported in the log, never half used."""
    with _lock:
        there = {p.stem: p for p in sorted(folder().glob("*.aidx"))} if folder().is_dir() else {}
        for name in [n for n in _open if n not in there or _open[n].path != there[n]]:
            _open.pop(name).file.close()
        for name, path in there.items():
            if name not in _open:
                try:
                    index = Index(path)
                    if index.network != name:
                        raise ValueError("the file name is not its network")
                    _open[name] = index
                except (OSError, ValueError, KeyError, struct.error) as exc:
                    log.warning("address index %s was left out: %s", path.name, exc)
        return dict(_open)


def find(network: str, address: str) -> dict | None:
    index = _open.get(network)
    if index is None:
        return None
    try:
        return index.find(address.strip())
    except (OSError, ValueError, IndexError, struct.error) as exc:
        log.warning("address index %s could not be read: %s", network, exc)
        return None


SHARED = {"liquidity-pool": "a trading pool", "vault": "a shared vault"}


PERSONAL = {"safe-wallet", "multisig-wallet", "smart-account", "deposit-forwarder", "empty", "gas-storage"}


def is_program(network: str, address: str) -> bool:
    """A contract that many unrelated people use, such as a token, a pool or a router: meeting there does not link two wallets. Wallet contracts are not meant."""
    found = find(network, address)
    return bool(found) and not {found["kind"], found["runs_kind"]} & PERSONAL


def short(network: str, address: str) -> dict | None:
    """What a list or a graph needs: the type, what a clone runs, and whether its code pools the money of many people."""
    found = find(network, address)
    if not found:
        return None
    kinds = {found["kind"], found["runs_kind"]}
    return {"title": found["title"], "kind": found["kind"], "runs_kind": found["runs_kind"], "meaning": found["runs_meaning"] or found["meaning"],
            "as_of": found["as_of"], "source": found["source"]["name"],
            "shared_funds": next((text for kind, text in SHARED.items() if kind in kinds), None), "sweeps": "deposit-forwarder" in kinds}


def same_program(found: dict, code_hex: str | None) -> dict:
    """Compare the index with the code that is at the address now."""
    if code_hex is None:
        return {"state": "not-checked", "text": "The live code could not be read, so the type was not confirmed."}
    code = bytes.fromhex(code_hex[2:] if code_hex.startswith("0x") else code_hex)
    if not code:
        return {"state": "gone", "text": "There is no code at this address now. The contract was destroyed, or the address was never a contract."}
    if not found.get("program_sha256"):
        return {"state": "contract", "text": "There is a contract at this address. Its exact program is not in the list of common programs, so only the type is known."}
    if hashlib.sha256(code).hexdigest() == found["program_sha256"]:
        return {"state": "confirmed", "text": "The live code is exactly the program that the index names."}
    return {"state": "different", "text": "The live code is another program than the index names. Use the live code, not this record."}


# ---- getting the files -------------------------------------------------------------------------------------------------
_progress: dict[str, dict] = {}
_thread: threading.Thread | None = None


class Refused(RuntimeError):
    """The file must not be used or does not fit. Trying again would not help."""


def wanted() -> dict:
    """The reviewed list: which files, from where, their size and SHA-256."""
    return json.loads((Path(__file__).parent / "address_index_files.json").read_text(encoding="utf-8"))


def _download(url: str, entry: dict, target: Path) -> None:
    """Stream one file to disk. Redirects are followed by hand, to the known hosts only; size and SHA-256 must match the reviewed list."""
    total, size, started = hashlib.sha256(), 0, time.time()
    with httpx.Client(timeout=httpx.Timeout(30, read=60), follow_redirects=False) as client:
        for _ in range(4):
            if not url.startswith(HOSTS):
                raise Refused(f"The download would leave the known hosts ({urlsplit(url).hostname}).")
            with client.stream("GET", url, headers={"User-Agent": "AMLPro"}) as answer:
                if answer.is_redirect:
                    url = urljoin(url, answer.headers.get("location", ""))
                    continue
                answer.raise_for_status()
                with open(target, "wb") as f:
                    for chunk in answer.iter_bytes(1 << 20):
                        size += len(chunk)
                        if size > entry["bytes"]:
                            raise Refused("The file is larger than the reviewed list says.")
                        total.update(chunk)
                        f.write(chunk)
                        _progress[entry["network"]].update(done_bytes=size, seconds=round(time.time() - started))
                    f.flush()
                    os.fsync(f.fileno())
                    if hasattr(os, "posix_fadvise"):
                        os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)   # a downloaded file need not fill the memory of a small server
                break
        else:
            raise Refused("The download was sent on too many times.")
    if size != entry["bytes"] or total.hexdigest() != entry["sha256"]:
        raise ValueError("the file is not the reviewed one (size or SHA-256 differ)")


def install(entry: dict, release: str) -> str:
    """Bring one file in, unless the same edition is there. The old edition answers until the new one is checked."""
    network, place = entry["network"], folder()
    final, note = place / f"{network}.aidx", place / f"{network}.sha256"
    state = _progress[network] = {"network": network, "status": "checking", "total_bytes": entry["bytes"], "done_bytes": 0, "as_of": entry["as_of"]}
    place.mkdir(parents=True, exist_ok=True)
    if final.exists() and final.stat().st_size == entry["bytes"] and note.exists() and note.read_text().strip() == entry["sha256"]:
        state.update(status="ready", done_bytes=entry["bytes"])
        return "present"
    others = sum(p.stat().st_size for p in place.glob("*.aidx") if p != final)
    limit = int(os.getenv("AMLPRO_ADDRESS_INDEX_MAX_MB") or MAX_MB) * 1_000_000
    if others + entry["bytes"] > limit:
        raise Refused(f"The address files together would be larger than the limit of {limit // 1_000_000} MB.")
    if shutil.disk_usage(place).free < entry["bytes"] + SPARE:
        raise Refused("There is not enough free disk for the address file.")
    part = place / f"{network}.part"
    try:
        state["status"] = "loading"
        names = [entry["file"], *entry.get("also_named", [])]       # only the SHA-256 decides which file it is
        for name in names:
            try:
                _download(release + name, entry, part)
                break
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 404 or name == names[-1]:
                    raise
        check = Index(part)
        check.file.close()
        if (check.network, check.records, check.as_of) != (network, entry["records"], entry["as_of"]):
            raise Refused("The file is not for the network, size or date that the reviewed list says.")
        with _lock:
            if network in _open:
                _open.pop(network).file.close()
            note.unlink(missing_ok=True)
            os.replace(part, final)
            note.write_text(entry["sha256"])
    finally:
        part.unlink(missing_ok=True)
    state["status"] = "ready"
    return "installed"


def refresh(pause=time.sleep) -> dict:
    """Install every file of the reviewed list. A failure of the network is tried again, a refusal is not."""
    plan = wanted()
    for entry in plan["files"]:
        for wait in (*RETRY, None):
            try:
                install(entry, plan["release"])
                break
            except Refused as exc:
                _progress[entry["network"]].update(status="refused", reason=str(exc))
                break
            except (httpx.HTTPError, OSError, ValueError, KeyError, struct.error) as exc:
                _progress[entry["network"]].update(status="failed", reason=f"{type(exc).__name__}: {str(exc)[:200]}")
                log.warning("address index %s: %s", entry["network"], exc)
                if wait is None:
                    break
                pause(wait)
        load()
    return status()


def enabled() -> bool:
    return os.getenv("AMLPRO_ADDRESS_INDEX", "on").strip().lower() not in {"off", "0", "false", "no"}


def start(ready=None) -> bool:
    """At the start of the application, beside it: the site answers at once, and the types appear when the file is there."""
    global _thread
    load()
    if not enabled() or (_thread and _thread.is_alive()):
        return False

    def work():
        while True:
            refresh()
            if ready:
                ready()
            if not any(f["status"] == "failed" for f in _progress.values()):
                return
            time.sleep(LATER)
    _thread = threading.Thread(target=work, name="address-index", daemon=True)
    _thread.start()
    return True


def status() -> dict:
    return {"indexes": [i.summary() for i in _open.values()], "addresses": sum(i.records for i in _open.values()), "files": list(_progress.values()),
            "enabled": enabled(), "not_found_means": SWEPT, "limits": LIMITS}
