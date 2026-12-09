"""Record a bounded, read-only block observation for the three priority networks."""

import asyncio
import json
from pathlib import Path

from app.chains.base import ChainError
from app.chains.registry import UnknownNetwork, get_adapter


async def observe(network):
    try:
        adapter = get_adapter(network)
        async with asyncio.timeout(25):
            status = await adapter.status()
            tip = status.get("latest_block")
            if type(tip) is not int or tip < 0:
                return {"network": network, "observation": "unavailable", "reason": "invalid_tip"}
            block = await adapter.block(max(0, tip - 1))
            return {"network": network, "observation": "observed", "block": block}
    except UnknownNetwork:
        return {"network": network, "observation": "disabled"}
    except ChainError as exc:
        return {"network": network, "observation": "unavailable", "reason": exc.code}
    except TimeoutError:
        return {"network": network, "observation": "unavailable", "reason": "timeout"}
    except (TypeError, ValueError):
        return {"network": network, "observation": "unavailable", "reason": "invalid_provider_response"}


async def main():
    rows = await asyncio.gather(*(observe(network) for network in ("bitcoin", "ethereum", "tron")))
    Path("block-evidence-smoke.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    for row in rows:
        detail = row.get("block", {}).get("height", row.get("reason", ""))
        print(f"{row['network']}: {row['observation']} {detail}")


if __name__ == "__main__":
    asyncio.run(main())
