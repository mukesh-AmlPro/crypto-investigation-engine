"""TEMPORARY probe branch (never merged): asks the public Sui GraphQL endpoints a few read-only queries."""
import json
import urllib.request

ADDR = "0x0000000000000000000000000000000000000000000000000000000000000005"  # Sui system state object owner area
Q = {
    "checkpoint": "{ checkpoint { sequenceNumber digest timestamp } chainIdentifier }",
    "balances": '{ address(address: "%s") { balances(first: 5) { nodes { coinType { repr } totalBalance } } } }',
    "txs_new": '{ transactions(last: 2, filter: { affectedAddress: "%s" }) { nodes { digest effects { status timestamp balanceChanges(first: 5) { nodes { owner { address } coinType { repr } amount } } } } } }',
    "txs_old": '{ transactionBlocks(last: 2, filter: { affectedAddress: "%s" }) { nodes { digest effects { status timestamp balanceChanges { nodes { owner { address } coinType { repr } amount } } } } } }',
    "type_fields": '{ __type(name: "Query") { fields { name } } }',
}
for url in ("https://graphql.mainnet.sui.io/graphql", "https://sui-mainnet.mystenlabs.com/graphql"):
    for name, q in Q.items():
        if "%s" in q:
            q = q % "0x5f3f2b3f2a6e8a5e2b7c1c2d5f6a7b8c9d0e1f2a3b4c5d6e7f8091a2b3c4d5e6"
        req = urllib.request.Request(url, data=json.dumps({"query": q}).encode(), headers={"Content-Type": "application/json", "User-Agent": "amlpro-probe"})
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                print("PROBE", url, name, r.status, r.read().decode()[:1500])
        except Exception as exc:
            body = getattr(exc, "read", lambda: b"")()
            print("PROBE", url, name, "ERR", type(exc).__name__, str(exc)[:200], body[:800])
