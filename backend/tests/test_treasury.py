"""S5.12.02 and S5.12.08: treasury flows, the proposal behind a payment, and the reconciliation report. TEST FIXTURE chain reads only."""
import asyncio
import csv
import io
import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.chains.abi import function_selector
from app.chains.base import NotConfigured, SourceUnavailable, transfer, ts_iso
from app.db import connect
from app.intel import governance, received_check, timelock, treasury as t, wallet_snapshot
from app.intel.kyt_report import digest
from app.main import app
from test_governance import adr, dyn, w
from test_monitoring import INV, as_user  # noqa: F401
from test_monitoring import setup as monitoring_setup  # noqa: F401

T, GOV, A, B, TOKEN, OLD = ("0x" + x * 40 for x in "abcdef")
NOW = int(datetime.now(timezone.utc).timestamp())
HEAD, START = 10_000, NOW - 10_000 * 12
tx = lambda n: "0x" + w(n)
at = lambda block: ts_iso(START + block * 12)


def move(n, block, amount, direction="out", other=A, asset="GOLD", contract=TOKEN, kind="token", **extra):
    ends = {"from_address": T, "to_address": other} if direction == "out" else {"from_address": other, "to_address": T}
    return {**transfer("ethereum", tx(n), **ends, amount=amount, asset=asset, contract=contract, kind=kind, timestamp=at(block), block=block, address=T), **extra}


coin = lambda *a, **k: move(*a, asset="ETH", contract=None, kind="internal", **k)
executed = lambda number=7, by=GOV: {"address": by, "topics": [t.EXECUTED], "data": "0x" + w(number)}


def operation(by=T):
    kind = next(k for k, v in timelock.OZ.items() if v == "carried out")
    return {"address": by, "topics": [kind, "0x" + "9" * 64, "0x" + w(0)], "data": "0x" + adr(A) + w(5) + w(96) + dyn(b"")}


class Chain:
    """TEST FIXTURE adapter: one history page, receipts, and balances per block."""
    id, name, symbol, family, history_note = "ethereum", "TEST FIXTURE", "ETH", "EVM", ""

    def __init__(self, items=(), reach=(0, 0, 0), fees=(), receipts=None, balances=None, now="1"):
        self.items, self.reach, self.fees, self.receipts, self.balances, self.now = list(items), reach, list(fees), receipts or {}, balances or {}, now
        self.rpc_endpoints, self.oldest, self.down, self.decimals = [{"name": "node one", "url": "https://one.test", "params": None}], 0, False, 0
        self.timelock = T

    def source_name(self):
        return "TEST FIXTURE"

    def history_candidates(self):
        return []

    async def history(self, address, limit, cursor):
        if self.down:
            raise SourceUnavailable("TEST FIXTURE down")
        return {"items": self.items, "next_cursor": None, "complete_history": not any(self.reach), "source": "TEST FIXTURE", "retrieved_at": at(HEAD),
                "read_from": dict(zip(("native", "internal", "token"), self.reach)), "fees_paid": self.fees}

    async def balance(self, address):
        return {"balance": self.now, "tokens": []}

    async def add_tokens_seen(self, address, balance, seen):
        return {**balance, "tokens": [{"asset": "GOLD", "contract": TOKEN, "balance": "4"}] if (TOKEN, "GOLD") in seen else []}

    async def _token_meta(self, contract):
        return "GOLD", self.decimals

    async def rpc(self, method, params, cache=True):
        if method == "eth_getTransactionReceipt":
            logs = self.receipts.get(params[0])
            if logs is None:
                raise SourceUnavailable("TEST FIXTURE pruned")
            return {"transactionHash": params[0], "logs": logs}
        if method == "eth_getBlockByNumber":
            return {"timestamp": hex(START + int(params[0], 16) * 12)}
        call, answers = params[0], {"votingPeriod()": 1, "votingDelay()": 1, "timelock()": int(self.timelock, 16)} if params[0]["to"] == GOV else {"getMinDelay()": 1}
        for signature, value in answers.items():
            if call["to"] in (GOV, T) and call["data"].startswith(function_selector(signature)):
                return "0x" + w(value)
        raise SourceUnavailable("TEST FIXTURE RPC error: execution reverted")

    async def request(self, method, url, *, json, **_):
        name, params = json["method"], json["params"]
        if name == "eth_blockNumber":
            return {"result": hex(HEAD)}
        if name == "eth_getBlockByNumber":
            return {"result": {"timestamp": hex(START + int(params[0], 16) * 12)}}
        if name == "eth_getCode":
            return {"result": "0x"}
        block, contract = int(params[1], 16), None if name == "eth_getBalance" else params[0]["to"]
        if block < self.oldest:
            raise NotConfigured("Archive requests require a personal token")
        value = [v for first, v in self.balances.get(contract, {0: 0}).items() if first <= block][-1]
        return {"result": "0x" if value is None else "0x" + w(value)}


@pytest.fixture(autouse=True)
def prices(monkeypatch):
    async def quote(keys, when):
        return {k: {"price": 2, "timestamp": int(datetime.now(timezone.utc).timestamp()), "confidence": 0.99} for k in keys if k.endswith(TOKEN)}
    monkeypatch.setattr(wallet_snapshot.usd_value, "fetch_prices", quote)


flows = lambda chain, **k: asyncio.run(t.flows("ethereum", T, adapter=chain, **k))
report = lambda chain: asyncio.run(t.reconcile("ethereum", T, {"email": "i@test"}, adapter=chain))
line = lambda r, asset="GOLD": next(a for a in r["assets"] if a["asset"] == asset)


# ---------------------------------------------------------------- flows
def test_flows_per_asset_and_month_leave_out_adverts_and_rank_recipients():
    d = flows(Chain([move(1, 9000, "10", "in"), move(2, 9100, "3"), move(3, 9200, "4", other=B), move(4, 100, "1", other=B),
                     move(5, 9300, "9", "in", asset="visit x.com", contract=OLD, flags=["advert_token"]), move(6, 9300, "0", flags=["zero_value"]),
                     move(7, 9300, "1", kind="nft")]))
    gold = d["assets"][-1]
    assert (gold["asset"], gold["incoming"], gold["outgoing"], gold["in_count"], gold["out_count"], gold["held_now"]) == ("GOLD", "10", "8", 1, 3, "4")
    assert sum(int(m["outgoing"]) for m in gold["months"]) == 8 and {m["month"] for m in gold["months"]} == {at(100)[:7], at(9000)[:7]}
    assert [(p["address"], p["usd_now"], p["payments"]) for p in d["recipients"]] == [(B, "10.00", 2), (A, "6.00", 1)]
    assert d["left_out"] == {"NFT transfers": 1, "zero-value, dust, look-alike and advert rows": 2} and d["complete"] and not d["not_read"]
    assert not d["sanctions_checked"] and "were not checked" in d["notes"][0]


def test_a_payment_is_tied_only_to_an_event_in_its_own_transaction():
    pays = [move(n, 9000 + n, "1") for n in range(1, 7)]
    d = flows(Chain(pays, receipts={tx(1): [executed(), operation()], tx(2): [], tx(3): [operation(OLD)], tx(5): [{**executed(), "data": "0x" + w(8)}], tx(6): [executed(by=OLD)]}))
    got = {p["tx_hash"]: p["link"] for p in d["payments"]}
    assert [got[tx(n)]["status"] for n in range(1, 7)] == ["linked", "none", "same_transaction", "not_checked", "linked", "same_transaction"]
    assert [(s["kind"], s["contract"]) for s in got[tx(1)]["steps"]] == [("proposal", GOV), ("operation", T)] and got[tx(5)]["steps"][0]["id"] == "8"
    assert got[tx(4)]["reason"] == "the receipt could not be read" and got[tx(3)]["steps"][0]["confirmed"] is False
    assert "nauthori" not in json.dumps(d)


def test_a_governor_that_names_another_timelock_is_not_said_to_be_of_this_treasury():
    chain = Chain([move(1, 9000, "1")], receipts={tx(1): [executed()]})
    chain.timelock = OLD
    link = flows(chain)["payments"][0]["link"]
    assert link["status"] == "same_transaction" and link["steps"][0]["confirmed"] and not link["steps"][0]["of_this_treasury"]


class Service:
    """TEST FIXTURE Safe Transaction Service: executed transactions, newest first, in the real form."""
    def __init__(self, rows=(), error=None):
        self.rows, self.error, self.pages = list(rows), error, 0

    async def transactions(self, safe, limit, offset=0):
        self.pages += 1
        if self.error:
            raise self.error
        return {"results": self.rows[offset:offset + limit], "next": "more" if len(self.rows) > offset + limit else None}


def signed(n, payment, nonce=4, **extra):
    return {"safe": T, "safeTxHash": tx(n), "transactionHash": tx(payment), "nonce": nonce, "confirmationsRequired": 2, "isExecuted": True,
            "confirmations": [{"owner": A, "submissionDate": at(1)}, {"owner": B, "submissionDate": at(2)}], **extra}


OK, MODULE = (next(k for k, v in t.SAFE_EVENTS.items() if v == kind) for kind in ("safe", "safe_module"))
old_safe = lambda n, by=T: {"address": by, "topics": [OK], "data": "0x" + w(n) + w(0)}


@pytest.fixture
def safe(monkeypatch):
    """The treasury is a Safe: it answers getThreshold() and nonce()."""
    def make(rows=(), error=None, answers=True):
        service, plain = Service(rows, error), Chain.rpc

        async def rpc(self, method, params, cache=True):
            if answers and method == "eth_call" and params[0]["to"] == T and params[0]["data"][:10] in map(function_selector, ("getThreshold()", "nonce()")):
                return "0x" + w(2)
            return await plain(self, method, params, cache)
        monkeypatch.setattr(Chain, "rpc", rpc)
        monkeypatch.setattr(t.safe_monitor, "_service", lambda network: service)
        return service
    return make


def test_a_payment_of_a_safe_shows_the_safe_transaction_and_its_signers(safe):
    service = safe([signed(50, 9), signed(51, 1), signed(52, 2, nonce=None)])
    new = {"address": T, "topics": [OK, tx(52)], "data": "0x" + w(0)}  # Safe 1.4 has the hash as a topic
    module = {"address": T, "topics": [MODULE, "0x" + adr(OLD)], "data": "0x"}
    d = flows(Chain([move(n, 9000 + n, "1") for n in range(1, 6)], receipts={tx(1): [old_safe(51)], tx(2): [new], tx(3): [module], tx(4): [old_safe(53, by=OLD)], tx(5): [old_safe(50)]}))
    got = {p["tx_hash"]: p["link"] for p in d["payments"]}
    one = got[tx(1)]["steps"][0]
    assert (one["kind"], one["id"], one["nonce"], one["required"], [c["owner"] for c in one["confirmations"]]) == ("safe", tx(51), 4, 2, [A, B])
    assert got[tx(2)]["steps"][0]["id"] == tx(52) and got[tx(2)]["steps"][0]["nonce"] is None
    assert (got[tx(3)]["steps"][0]["kind"], got[tx(3)]["steps"][0]["id"]) == ("safe_module", OLD)
    assert got[tx(4)]["status"] == "none"  # another Safe's event says nothing about this treasury
    assert "confirmations" not in got[tx(5)]["steps"][0]  # the service names another transaction for this hash
    assert d["links"] == {"linked": 4, "none": 1} and d["carried_by"] == {"safe": 3, "safe_module": 1} and service.pages == 1
    assert any("1 of 3 Safe transaction(s) are not known" in n for n in d["notes"]) and t.SAFE_NOTE in d["notes"] and "nauthori" not in json.dumps(d)


@pytest.mark.parametrize("rows, error, text", [((), SourceUnavailable("TEST FIXTURE down"), "TEST FIXTURE down"), ([None], None, "unexpected answer"), ((), None, "not among the newest")])
def test_without_the_service_the_safe_transaction_is_still_shown(safe, rows, error, text):
    safe(rows, error)
    d = flows(Chain([move(1, 9000, "1")], receipts={tx(1): [old_safe(51)]}))
    assert d["payments"][0]["link"]["status"] == "linked" and any(text in n for n in d["notes"])


def test_an_event_in_the_form_of_a_safe_is_not_enough_and_the_service_is_asked_only_for_safes(safe):
    service = safe(answers=False)
    d = flows(Chain([move(1, 9000, "1")], receipts={tx(1): [old_safe(51)]}))
    assert d["payments"][0]["link"]["status"] == "same_transaction" and d["payments"][0]["link"]["steps"][0]["confirmed"] is not True
    service.pages = 0
    flows(Chain([move(1, 9000, "1")], receipts={tx(1): []}))
    assert service.pages == 0


def test_a_recipient_with_a_warning_is_always_listed_and_the_callers_labels_are_used(monkeypatch):
    seen, bad = [], "0x" + w(1)[-40:]
    monkeypatch.setattr(t, "MAX_RECIPIENTS", 1)
    monkeypatch.setattr(governance.smart_account, "delegate_facts", lambda n, a, tenant: seen.append(tenant) or
                        {"labels": [], "sanctions": "x", "warning": ["Sanctions list: x"] if a == bad else []})
    d = flows(Chain([move(1, 9000, "9"), move(2, 9000, "5", other=B), move(3, 9000, "1", other=bad)]), tenant_id="other")
    assert [p["address"] for p in d["recipients"]] == [A, bad] and set(seen) == {"other"}


def test_what_was_not_read_is_named():
    d = flows(Chain([move(1, 9000, "1"), {**move(1, 9000, "2"), "timestamp": at(9001)}], reach=(0, None, 500)))
    text = " ".join(d["not_read"])
    assert "Token transfers in blocks 0 to 500" in text and "inside contract calls were not read" in text and "two different blocks or times" in text and "sums can be too high" in text and not d["complete"]
    chain = Chain()
    chain.down = True
    with pytest.raises(SourceUnavailable, match="payments are unknown"):
        flows(chain)


# ---------------------------------------------------------------- reconciliation
def test_opening_in_out_and_fees_give_the_closing_balance():
    r = report(Chain([coin(1, 600, "3", "in"), coin(2, 700, "1"), move(3, 800, "7", "in"), move(4, 400, "50", "in")], reach=(0, 0, 500), fees=[[650, 10 ** 17]],
                     balances={None: {0: 0, 600: 19 * 10 ** 17}, TOKEN: {0: 5, 800: 12}}))
    gold, eth = line(r), line(r, "ETH")
    assert (eth["state"], eth["opening"], eth["incoming"], eth["outgoing"], eth["fees"], eth["closing"]) == ("AGREES", "0", "3", "1", "0.1", "1.9")
    assert (gold["state"], gold["opening"], gold["incoming"], gold["closing"], gold["from_block"], gold["rows_outside"]) == ("AGREES", "5", "7", "12", 501, 1)
    assert r["period"]["last_block"] <= HEAD - received_check.MARGIN_SECONDS // 12 and len(r["entries"]) == 4
    assert r["content_sha256"] == digest(r) and "0 differ and 0 could" in r["statement"] and "Of the 1 that were paid out, 1 agree" in r["statement"]


def test_a_difference_is_named_with_its_size_and_no_cause():
    gold = line(report(Chain([move(1, 800, "7", "in")], balances={TOKEN: {0: 0, 800: 6}})))
    assert (gold["state"], gold["difference"], gold["expected"]) == ("DIFFERENT", "-1", "7")
    assert gold["reason"] == "the balance is 1 GOLD lower than the transfers explain"


def test_not_checkable_says_why():
    chain = Chain([move(1, 800, "7", "in")], reach=(0, None, 500), balances={TOKEN: {0: 0, 800: 7}})
    chain.oldest = 9000
    r = report(chain)
    assert "inside contract calls, were not read" in line(r, "ETH")["reason"]
    assert line(r)["reason"] == "no public node gave the balance at block 500" and line(r)["closing"] == "7" and line(r)["difference"] is None
    chain.reach = (0, 0, 0)  # read to the start of the chain: the opening balance is zero and no old state is needed
    assert line(report(chain))["state"] == "AGREES"
    chain.decimals = None
    assert "number of decimals" in line(report(chain))["reason"]
    late = Chain([move(1, 9999, "7", "in")], reach=(0, 0, 9995))
    assert "too new" in line(report(late))["reason"]
    assert "no readable amount" in line(report(Chain([move(1, 800, None, "in")])))["reason"]


def test_a_token_that_did_not_exist_yet_opens_at_zero_and_other_networks_do_not_guess_fees():
    chain = Chain([move(1, 800, "7", "in")], reach=(0, 0, 500), fees=[[900, 5]], balances={TOKEN: {0: None, 700: 0, 800: 7}})
    assert line(report(chain))["state"] == "AGREES"
    chain.id = "base"
    assert "not the whole cost" in line(report(chain), "ETH")["reason"]


def test_the_payments_come_before_airdrops_when_there_are_too_many_assets(monkeypatch):
    monkeypatch.setattr(t, "MAX_CHECKED", 2)
    r = report(Chain([move(1, 800, "7", "in", asset="DROP", contract=OLD), move(2, 800, "7", "in", asset="DROP", contract=OLD), move(3, 900, "1")]))
    assert [a["asset"] for a in r["assets"]] == ["ETH", "GOLD"] and r["assets_not_checked"] == [{"asset": "DROP", "contract": OLD, "rows": 2}]


# ---------------------------------------------------------------- routes
def test_routes_need_a_session_are_metered_and_files_are_gated_and_audited(monkeypatch):
    client, path = TestClient(app), f"/api/v1/intel/defi/ethereum/treasury/{T}"
    app.dependency_overrides.clear()
    assert [client.get(path + tail).status_code for tail in ("", "/reconciliation", "/reconciliation/export")] == [401] * 3
    as_user(INV)
    chain = Chain([move(1, 800, "7", "in", asset="=1+1")], balances={TOKEN: {0: 0, 800: 7}})
    monkeypatch.setattr(t.smart_account, "_adapter", lambda network: chain)
    assert client.get(path).json()["assets"][-1]["incoming"] == "7"
    assert client.get(path + "/reconciliation").json()["entries"] == 1
    monkeypatch.setattr("app.entitlements.can_download", lambda user: False)
    assert client.get(path + "/reconciliation/export").status_code == 402
    monkeypatch.setattr("app.entitlements.can_download", lambda user: True)
    got = client.get(path + "/reconciliation/export?format=json")
    assert got.json()["content_sha256"] == digest(got.json()) and "attachment" in got.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(client.get(path + "/reconciliation/export").text)))
    assert ["entry", "1.asset", "'=1+1"] in rows and all(len(r) == 3 for r in rows)
    assert client.get(path + "/reconciliation/export?format=pdf").status_code == 422 and client.get(path[:-1]).status_code == 422
    chain.down = True
    assert client.get(path).status_code == 503
    with connect() as db:
        logged = [json.loads(r[0]) for r in db.execute("SELECT details_json FROM audit_log WHERE action='treasury.reconciliation_exported' ORDER BY rowid")]
        used = [r["status"] for r in db.execute("SELECT status FROM search_usage WHERE user_id=? ORDER BY id", (INV["id"],))]
    assert [x["format"] for x in logged] == ["json", "csv"] and logged[0]["file_sha256"] == got.headers["x-content-sha256"]
    assert used == ["consumed"] * 4 + ["released"]
