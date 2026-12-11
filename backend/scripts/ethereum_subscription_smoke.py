"""Read-only smoke test for PublicNode's free Ethereum newHeads WebSocket subscription.

A head is only a trigger to fetch normal address history; this is not wallet-specific streaming.
"""
import asyncio
import json
import os
import time
from urllib.parse import urlsplit

import websockets

DEFAULT_URL = "wss://ethereum-rpc.publicnode.com"


async def check() -> tuple[str, str]:
    url = (os.getenv("AMLPRO_SOURCE_ETHEREUM_WS_URL") or os.getenv("ETHEREUM_WS_URL") or DEFAULT_URL).strip()
    parsed = urlsplit(url)
    if parsed.scheme != "wss" or not parsed.hostname:
        raise ValueError("Ethereum subscription endpoint must use wss://")
    async with websockets.connect(url, open_timeout=10, close_timeout=3,
                                  ping_interval=20, ping_timeout=20, max_size=1_048_576) as ws:
        await ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_subscribe", "params": ["newHeads"]}))
        subscription_id = None
        deadline = time.monotonic() + 45
        block_number = None
        while time.monotonic() < deadline and block_number is None:
            message = json.loads(await asyncio.wait_for(ws.recv(), timeout=max(1, deadline - time.monotonic())))
            if message.get("id") == 1:
                if message.get("error") or not isinstance(message.get("result"), str):
                    raise RuntimeError("Ethereum WebSocket rejected newHeads subscription")
                subscription_id = message["result"]
                continue
            params = message.get("params", {})
            result = params.get("result") if isinstance(params, dict) else None
            if (subscription_id and message.get("method") == "eth_subscription"
                    and params.get("subscription") == subscription_id and isinstance(result, dict)):
                number = result.get("number")
                block_hash = result.get("hash")
                if (isinstance(number, str) and number.startswith("0x")
                        and isinstance(block_hash, str) and len(block_hash) == 66 and block_hash.startswith("0x")):
                    block_number = number
        if not subscription_id or not block_number:
            raise TimeoutError("No valid Ethereum newHeads notification arrived within 45 seconds")
        await ws.send(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "eth_unsubscribe", "params": [subscription_id]}))
        unsubscribe_deadline = time.monotonic() + 5
        while time.monotonic() < unsubscribe_deadline:
            response = json.loads(await asyncio.wait_for(ws.recv(), timeout=max(1, unsubscribe_deadline - time.monotonic())))
            if response.get("id") == 2:
                if response.get("result") is not True:
                    raise RuntimeError("Ethereum WebSocket unsubscribe did not confirm")
                return parsed.hostname, block_number
        raise TimeoutError("Ethereum WebSocket unsubscribe acknowledgement timed out")


if __name__ == "__main__":
    host, number = asyncio.run(check())
    print(f"Ethereum newHeads read-only subscription passed: provider={host}, block={number}")
