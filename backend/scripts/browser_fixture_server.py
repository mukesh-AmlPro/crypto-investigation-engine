"""AMLPro with invented blockchain data, for the browser lookup check (CI and local only, throwaway database).

Every other part is the real application: the page sends its normal requests and the server builds its normal answers. Only the network
adapters are replaced, before the app is imported, so no provider is called and the result is the same on every run.
Run: uvicorn scripts.browser_fixture_server:app --port 8766 (with PYTHONPATH=.)
"""
import os
import sys

if os.getenv("ENVIRONMENT", "").lower() == "production":
    sys.exit("refusing to serve fixture data in production")

from app.chains import registry  # noqa: E402
from app.chains.base import ChainAdapter, ChainError, transfer  # noqa: E402
from app.chains.validation import InvalidAddress  # noqa: E402

WALLET, SENDER, SCAM, SHOP = ("1FixtureWa11etxxxxxxxxxxxxxxxxxxxx", "1FixtureSenderxxxxxxxxxxxxxxxxxxxx",
                              "1FixtureScamxxxxxxxxxxxxxxxxxxxxxx", "1FixtureShopxxxxxxxxxxxxxxxxxxxxxx")
ROWS = [("a1" * 32, SENDER, WALLET, "2", "2026-01-02T10:00:00+00:00"), ("b2" * 32, WALLET, SCAM, "0.5", "2026-01-03T10:00:00+00:00"),
        ("c3" * 32, WALLET, SHOP, "0.25", "2026-01-04T10:00:00+00:00"), ("d4" * 32, SENDER, WALLET, "1", "2026-01-05T10:00:00+00:00"),
        ("e5" * 32, WALLET, SHOP, "0.25", "2026-01-06T10:00:00+00:00"), ("f6" * 32, SENDER, SHOP, "0.1", "2026-01-07T10:00:00+00:00")]
NO_TRANSFERS = "99" * 32  # mined, but the source could not say what moved


class FixtureChain(ChainAdapter):
    id, name, symbol, decimals, family = "bitcoin", "Bitcoin", "BTC", 8, "UTXO"
    sources = [{"name": "TEST FIXTURE", "url": "test://", "type": "test", "notes": "invented data"}]

    def validate(self, address):
        if address not in (WALLET, SENDER, SCAM, SHOP):
            raise InvalidAddress("Not a valid Bitcoin address")
        return address

    def _rows(self, wanted, address=None):
        return [transfer(self.id, h, from_address=f, to_address=t, amount=a, asset="BTC", timestamp=when, block=900000, status="confirmed",
                         source="TEST FIXTURE", address=address) for h, f, t, a, when in ROWS if wanted(h, f, t)]

    async def balance(self, address):
        return self.balance_result(address, "1.75")

    async def history(self, address, limit=50, cursor=None):
        rows = self._rows(lambda h, f, t: address in (f, t), address)
        return self.history_result(address, rows[::-1], complete=True)

    async def transaction(self, tx_hash):
        if tx_hash == NO_TRANSFERS:
            return self.tx_result(tx_hash, block=900000, extra={"from": SENDER, "to": SHOP, "receipt_unavailable": True})
        rows = self._rows(lambda h, f, t: h == tx_hash)
        if not rows:
            raise ChainError("TEST FIXTURE: no such transaction")
        return self.tx_result(tx_hash, transfers=rows, block=900000, status="confirmed", timestamp=rows[0]["timestamp"])


_real = registry.get_adapter


def fixture_adapter(network, **options):
    """Bitcoin is invented; the other networks are only listed, and the browser check never looks anything up on them."""
    return FixtureChain() if network == "bitcoin" else _real(network, **options)


registry.get_adapter = fixture_adapter
from app.db import connect  # noqa: E402
from app.intel import sanctions  # noqa: E402
from app.intel.labels import add_label  # noqa: E402
from app.main import app  # noqa: E402,F401
from app import subject_context  # noqa: E402

# The bar that carries a wallet from tool to tool checks addresses itself; here it accepts the four invented ones and nothing else of Bitcoin.
_check = subject_context.validate
subject_context.validate = lambda network, address: FixtureChain().validate(address) if network == "bitcoin" else _check(network, address)

with connect() as _db:  # one list version, so screening can answer, and one scam label
    sanctions.ensure_schema(_db)
    if not _db.execute("SELECT 1 FROM sanctions_versions WHERE id='fixture'").fetchone():
        _db.execute("INSERT INTO sanctions_versions (id,source,url,retrieved_at,publish_date,status) VALUES ('fixture','OFAC','test://',?,'12/02/2026','success')",
                    (sanctions.now(),))
        _db.execute("INSERT INTO sanctions_addresses (id,source,address,address_key,currency_code,networks,entity_name,programs,first_version,last_version) "
                    "VALUES ('fixture','OFAC','1FixtureListedxxxxxxxxxxxxxxxxxxxx','fixture-listed','XBT','[\"bitcoin\"]','TEST FIXTURE ENTITY','[]','fixture','fixture')")
        add_label(_db, network="bitcoin", address=SCAM, label="Scam wallet (TEST FIXTURE)", category="scam", classification="INDEPENDENTLY VERIFIED",
                  source="TEST FIXTURE", source_url="https://example.test/", tenant_id="default")
