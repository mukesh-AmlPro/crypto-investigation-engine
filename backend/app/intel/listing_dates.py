"""When an address entered the official list (S7.21.18): what an archive of OFAC's list shows, and nothing beyond it.

OFAC's file names no date for an address. A public archive (MIT licence, open_lists/ofac_address_dates.json) kept the addresses of the list whenever they
changed, so it shows the first archived edition that holds an address and the one before it. For a past day it shows what the archived edition of that
time held. Where the archive is silent the answer is "not known"; an address that was not listed on a day was not cleared on that day.
"""
import bisect
import functools
import json
from pathlib import Path

from app.intel.sanctions import key_for

FILE = Path(__file__).parent / "open_lists" / "ofac_address_dates.json"
SOURCE = "Public archive of the OFAC address list (0xB10C, MIT licence)"


@functools.lru_cache(maxsize=1)
def _archive() -> tuple[list[str], dict[str, int], dict[str, int]]:
    data = json.loads(FILE.read_text(encoding="utf-8"))
    return data["editions"], {key_for(a): i for a, i in data["first"].items()}, {key_for(a): i for a, i in data["removed"].items()}


def entry(address: str) -> dict | None:
    """The first archived edition with this address, and the last one without it (None when it stood there from the start)."""
    days, first, removed = _archive()
    i = first.get(key_for(address))
    if i is None:
        return None
    return {"first": days[i], "before": days[i - 1] if i else None, "removed": days[removed[key_for(address)]] if key_for(address) in removed else None, "source": SOURCE}


def on(address: str, day: str | None) -> dict | None:
    """What the edition that stood on this day (YYYY-MM-DD) held about the address. None: no archived edition is that old, or the day is not known."""
    days, first, removed = _archive()
    at = bisect.bisect_right(days, str(day or "")[:10]) - 1
    if at < 0 or not day:
        return None
    i, gone = first.get(key_for(address)), removed.get(key_for(address))
    return {"edition": days[at], "listed": i is not None and i <= at and (gone is None or at < gone), "source": SOURCE}
