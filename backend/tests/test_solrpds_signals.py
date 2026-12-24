"""SolRPDS liquidity-removal signal: provenance, exact match, and strict separation from risk."""
import gzip
import hashlib

from fastapi.testclient import TestClient

from app.auth import get_current_user
from app.central_intel import lookup
from app.chains.validation import validate
from app.db import connect
from app.intel import open_lists
from app.intel.labels import labels_for
from app.main import app

USER = {"id": "inv-1", "email": "inv@example.test", "role": "investigator", "tenant_id": "default", "is_active": True}


def _first():
    return next(iter(open_lists._solana_tokens()))


def test_the_list_matches_its_provenance_and_every_token_is_a_valid_address():
    raw = gzip.decompress((open_lists.HERE / "solana_liquidity_removed.tsv.gz").read_bytes())
    m, tokens = open_lists.solana_meta(), open_lists._solana_tokens()
    assert hashlib.sha256(raw).hexdigest() == m["sha256"] and len(tokens) == m["tokens"] == 15141
    assert m["licence"] == "CC BY 4.0" and m["revision"] in m["url"] and "Alhaidari" in m["credit"]
    assert all(validate("solana", t) == t for t in tokens)
    assert all(pools > 0 and first <= last <= m["cutoff"] for pools, first, last in tokens.values())


def test_widely_traded_tokens_are_not_listed():
    for mint in ("So11111111111111111111111111111111111111112", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
                 "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB", "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"):
        assert open_lists.solana_token(mint) is None


def test_the_signal_is_a_research_observation_and_never_a_label():
    mint = _first()
    with connect() as db:
        r = lookup(db, "solana", mint)
        assert labels_for(db, "solana", [mint]) .get(mint, []) == []
        assert lookup(db, "solana", mint, for_export=True)["research_observations"] == []
        assert lookup(db, "bitcoin", mint)["research_observations"] == []
    [x] = r["research_observations"]
    assert "not proof" in x["text"] and "abandoned" in x["text"] and x["credit"] and "scam" not in x["text"].lower()
    assert r["attributed_labels"] == r["unverified_intelligence"] == r["official_sanctions"] == []
    assert open_lists.solana_token(mint.swapcase()) is None


def test_an_investigator_gets_it_for_an_exact_address():
    app.dependency_overrides[get_current_user] = lambda: USER
    d = TestClient(app).get(f"/api/v1/intel/central/solana/{_first()}").json()
    assert d["summary"]["research_observations"] == 1 and d["research_observations"][0]["dataset"] == "SolRPDS study"
