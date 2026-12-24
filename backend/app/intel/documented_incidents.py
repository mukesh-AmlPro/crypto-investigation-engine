"""Attack transactions that a named public analysis documents (documented_incidents.json).

The list is small and fixed: every item names its source, and the same items are shown as examples on the Transaction page.
"""
import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _index() -> dict[tuple[str, str], dict]:
    data = json.loads(Path(__file__).with_name("documented_incidents.json").read_text(encoding="utf-8"))
    return {(item["network"], item["tx_hash"].lower()): item for item in data["items"]}


def find(network: str, tx_hash: str) -> dict | None:
    """The documented incident this transaction belongs to, or None."""
    return _index().get((network, tx_hash.strip().lower()))
