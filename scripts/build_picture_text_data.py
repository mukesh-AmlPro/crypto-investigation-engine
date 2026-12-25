#!/usr/bin/env python3
"""Make frontend/vendor/tesseract/eng-no-words.traineddata from Tesseract's small English model (roadmap S8.20.02).

The upstream file is 90% English word list. Wallet addresses are not English words, and docs/benchmarks/picture_text.json was read equally well
without the list, so it is left out: 418 KB instead of 4.1 MB. The recognition network itself is unchanged.

Upstream (Apache-2.0): https://github.com/tesseract-ocr/tessdata_fast/blob/main/eng.traineddata
python scripts/build_picture_text_data.py eng.traineddata
"""
import hashlib
import struct
import sys
from pathlib import Path

UPSTREAM = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
WORD_LIST = 19  # TESSDATA_LSTM_SYSTEM_DAWG in Tesseract's tessdatamanager.h
OUT = Path(__file__).resolve().parents[1] / "frontend" / "vendor" / "tesseract" / "eng-no-words.traineddata"


def without(data: bytes, drop: int) -> bytes:
    """The file is a count, one 64-bit offset per part (-1: absent) and the parts."""
    count = struct.unpack_from("<i", data)[0]
    offsets = struct.unpack_from(f"<{count}q", data, 4)
    starts = sorted((o, i) for i, o in enumerate(offsets) if o >= 0)
    ends = [o for o, _ in starts[1:]] + [len(data)]
    parts = {i: data[o:end] for (o, i), end in zip(starts, ends) if i != drop}
    head, body, new = 4 + 8 * count, b"", [-1] * count
    for i in sorted(parts):
        new[i] = head + len(body)
        body += parts[i]
    return struct.pack("<i", count) + struct.pack(f"<{count}q", *new) + body


if __name__ == "__main__":
    source = Path(sys.argv[1]).read_bytes()
    if hashlib.sha256(source).hexdigest() != UPSTREAM:
        sys.exit("This is not the reviewed upstream file.")
    made = without(source, WORD_LIST)
    OUT.write_bytes(made)
    print(f"{OUT.name}: {len(made)} bytes, SHA-256 {hashlib.sha256(made).hexdigest()}")
