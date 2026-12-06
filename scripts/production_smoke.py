"""TEMPORARY probe branch (never merged): asks the public Sui GraphQL endpoint read-only queries."""
import json
import urllib.request

URL = "https://graphql.mainnet.sui.io/graphql"


def q(query, label):
    req = urllib.request.Request(URL, data=json.dumps({"query": query}).encode(), headers={"Content-Type": "application/json", "User-Agent": "amlpro-probe"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            body = r.read().decode()
    except Exception as exc:
        body = "ERR " + str(exc) + " " + getattr(exc, "read", lambda: b"")().decode()[:600]
    print("PROBE", label, body[:1800])
    try:
        return json.loads(body)
    except Exception:
        return {}


d = q("{ transactions(last: 20) { nodes { digest sender { address } } } }", "recent")
node = next(n for n in d["data"]["transactions"]["nodes"] if n["sender"])
addr, dig = node["sender"]["address"], node["digest"]
q('{ address(address: "%s") { balances(first: 5) { nodes { coinType { repr } totalBalance } } } }' % addr, "balances")
q('{ transactions(last: 2, filter: { affectedAddress: "%s" }) { pageInfo { hasPreviousPage startCursor } nodes { digest sender { address } '
  'effects { status timestamp checkpoint { sequenceNumber } gasEffects { gasSummary { computationCost storageCost storageRebate } } '
  'balanceChanges(first: 10) { nodes { owner { address } coinType { repr } amount } } } } } }' % addr, "history")
q('{ transaction(digest: "%s") { digest sender { address } effects { status timestamp checkpoint { sequenceNumber } '
  'balanceChanges(first: 10) { nodes { owner { address } coinType { repr } amount } } } } }' % dig, "tx")
q('{ coinMetadata(coinType: "0x2::sui::SUI") { decimals symbol name } }', "meta")
q('{ __type(name: "TransactionFilter") { inputFields { name } } }', "filter_fields")
q('{ __type(name: "ExecutionStatus") { enumValues { name } } }', "status_enum")
