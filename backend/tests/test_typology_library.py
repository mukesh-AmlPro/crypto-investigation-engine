"""S7.12: the typology library (frontend/playbooks.js) covers every rule that runs and states the real thresholds.

The library is the one source of the text. These tests read it and compare it with the detectors, so a new rule without
an entry, or a changed threshold with old text, fails here. All data below is invented.
"""
import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from app.intel import assistant, dead_ends, monitor_behaviour, poisoning
from app.intel.behaviour import analyse

ROOT = Path(__file__).resolve().parents[2]
JS = (ROOT / "frontend" / "playbooks.js").read_text(encoding="utf-8")
LIBRARY = json.loads(re.search(r"const TYPOLOGY_LIBRARY = (\[.*?\n\]);", JS, re.S).group(1))
BY_RULE = {rule: entry for entry in LIBRARY for rule in entry["rules"]}
INTEL = ROOT / "backend" / "app" / "intel"


def _source(name):
    return (INTEL / name).read_text(encoding="utf-8")


def _one(pattern, text):
    found = re.search(pattern, text)
    assert found, f"detector source no longer matches {pattern!r}; review the library entry"
    return found.group(1)


def _says(rule_id, *phrases):
    for phrase in phrases:
        assert phrase in BY_RULE[rule_id]["rule"], f"{rule_id}: library rule should say {phrase!r}"


def _emitted():
    ids = {f"behaviour:{i['id']}" for i in analyse([], "a")["indicators"]}
    ids |= {f"assistant:{i}" for i in assistant.analyse([], "a", "ethereum")["checked"]}
    ids |= {f"history_flag:{i}" for i in poisoning.FLAGS}
    ids |= {f"trace:{i}" for i in dead_ends.ACTION}
    ids |= {f"monitor:{i}" for i in re.findall(r'_raise_alert\(db, watch, "(\w+)"', _source("monitor_behaviour.py"))}
    return ids | {"monitor:exchange_deposit", "monitor:bridge_deposit"}


def test_every_rule_has_an_entry_with_all_fields():
    assert _emitted() <= set(BY_RULE), sorted(_emitted() - set(BY_RULE))
    assert set(BY_RULE) <= _emitted(), "library names a rule that no longer runs"
    # Every literal finding id in the assistant is listed in "checked", so the runtime list above is complete.
    literal = set(re.findall(r'_finding\("(\w+)"', _source("assistant.py")))
    assert {f"assistant:{i}" for i in literal} <= set(BY_RULE)
    assert len({e["id"] for e in LIBRARY}) == len(LIBRARY)
    for entry in LIBRARY:
        for field in ("id", "group", "title", "scope", "looksLike", "rule", "example", "counterexample", "appears",
                      "methodology"):
            assert entry[field].strip(), (entry["id"], field)
        for field in ("ordinary", "limitations", "nextChecks"):
            assert entry[field] and all(x.strip() for x in entry[field]), (entry["id"], field)
        assert entry["example"].startswith("Invented example")
        assert not {"sourceUrl", "sourceLabel"} & set(entry)  # the repository is private: no file names or links to it in the page


def test_behaviour_thresholds_match_code():
    code = _source("behaviour.py")
    minutes = _one(r"ti <= to <= ti \+ timedelta\(minutes=(\d+)\)", code)
    pct = int(Decimal(_one(r'ao >= ai \* Decimal\("([\d.]+)"\)', code)) * 100)
    pairs = _one(r"len\(pairs\) >= (\d+)", code)
    _says("behaviour:rapid_movement", f"{pct}%", f"within {minutes} minutes", f"at least {pairs} such in/out pairs")
    words = {"5": "five"}
    recipients = words[_one(r"len\(r\) >= (\d+)", code)]
    assert words[_one(r"len\(window\) >= (\d+)", code)] == recipients
    burst = _one(r"<= ti \+ timedelta\(minutes=(\d+)\)\}", code)
    _says("behaviour:splitting", f"at least {recipients} distinct recipients", f"within {burst} minutes")
    _says("behaviour:possible_layering", f"at least {pairs} same-asset", f"{pct}%", f"within {minutes} minutes",
          f"at least {recipients} distinct recipients", f"within {burst} minutes")
    _says("behaviour:consolidation", f"At least {_one(r'len\(senders\) >= (\d+)', code)} distinct senders",
          f"within {_one(r'to - timedelta\(hours=(\d+)\)', code)} hours")
    share = int(Decimal(_one(r'amounts\[0\] < amounts\[1\] \* Decimal\("([\d.]+)"\)', code)) * 100)
    _says("behaviour:peel_chain_like", f"at least {_one(r'len\(peel\) >= (\d+)', code)} spends",
          f"less than {share}%", "exactly two")
    _says("behaviour:dormant_activation", f"at least {_one(r'tb - ta >= timedelta\(days=(\d+)\)', code)} days")
    _says("behaviour:unusual_frequency", f"at least {_one(r'peak >= (\d+)', code)} transfers",
          f"{_one(r't - timedelta\(hours=(\d+)\)', code)}-hour window")
    _says("behaviour:repeated_counterparty", f"At least {_one(r'if n >= (\d+)\]', code)} transfers",
          f"Up to {_one(r'cps\.most_common\((\d+)\)', code)} counterparties")
    _says("behaviour:high_volume", f"at least {_one(r'v >= med \* (\d+)', code)} times",
          f"at least {_one(r'len\(vals\) >= (\d+)', code)} transfers")


def test_assistant_and_history_flag_thresholds_match_code():
    code = _source("assistant.py")
    for asset, limit in assistant.DUST.items():
        assert re.search(rf"\b{asset} {re.escape(limit)}[,)]", BY_RULE["assistant:dust_transfers"]["rule"]), asset
    _says("assistant:dust_transfers", f"at least {_one(r'len\(dust\) >= (\d+)', code)} incoming")
    _says("history_flag:dust_token", f"below {poisoning.DUST:f}")
    # Both detectors use the same address comparison key.
    assert assistant._key is poisoning._key
    key_code = _source("poisoning.py")
    first = _one(r'return a\[:(\d+)\] \+', key_code)
    last = _one(r'\+ a\[-(\d+):\]', key_code)
    _says("assistant:address_poisoning", f"first {first} and last {last} characters",
          "Both transaction references", "payment count", "A tie at the top flags none")
    _says("assistant:unsolicited_tokens", f"At least {_one(r'len\(unsolicited\) >= (\d+)', code)} distinct")
    _says("assistant:repeated_transfers", f"at least {_one(r'if len\(hashes\) >= (\d+)\]', code)} outgoing")
    _says("assistant:repeated_payout_ratio", f"within {_one(r'ts - start <= timedelta\(minutes=(\d+)\)', code)} minutes",
          f"at least {_one(r'if len\(xs\) >= (\d+)', code)} times")


def test_watch_alert_thresholds_match_code():
    code = _source("monitor_behaviour.py")
    low, high = (int(x * 100) for x in (monitor_behaviour.SHARE_LOW, monitor_behaviour.SHARE_HIGH))
    through = int(monitor_behaviour.PASS_THROUGH_WINDOW / timedelta(minutes=1))
    back = int(monitor_behaviour.CIRCULAR_WINDOW / timedelta(hours=1))
    busy = f"more than {monitor_behaviour.BUSY_WINDOW_TRANSFERS} later transfers"
    _says("monitor:rapid_pass_through", f"{low}% to {high}%", f"within {through} minutes", busy)
    _says("monitor:circular_flow", f"{low}% to {high}%", f"within {back} hours", busy)
    _says("monitor:coordinated_wallets", f"At least {monitor_behaviour.COORDINATED_WALLETS} wallets",
          f"within {int(monitor_behaviour.COORDINATED_WINDOW / timedelta(hours=1))} hours")
    default = _one(r'getenv\("AMLPRO_DORMANT_DAYS", "(\d+)"\)', code)
    _says("monitor:dormant_reactivated", f"at least {default} days", f"not below {_one(r'return max\((\d+), int', code)}")
    _says("monitor:velocity_spike", f"higher of {_one(r'limit = max\((\d+),', code)} or "
          f"{_one(r'limit = max\(\d+, (\d+) \* average', code)} times",
          f"last {_one(r'timedelta\(days=(\d+)\)\)\.date', code)} days",
          f"at least {_one(r'len\(history\) >= (\d+)', code)} earlier")
    band = int(Decimal(_one(r'low = Decimal\(limit\) \* Decimal\("([\d.]+)"\)', code)) * 100)
    _says("monitor:possible_structuring", f"at least {_one(r'len\(hashes\) < (\d+)', code)} transfers",
          f"at least {band}% and below 100%")
    _says("monitor:correlated_alerts", f"At least {_one(r'len\(types\) >= (\d+)', code)} different",
          f"within {_one(r'now - timedelta\(hours=(\d+)\)', code)} hour")


# ---------------------------------------------------------------- the invented examples behave as written

def _t(tx, direction, amount, when, other, asset="ETH", **extra):
    frm, to = (other, "me") if direction == "in" else ("me", other)
    return {"tx_hash": tx, "direction": direction, "amount": str(amount), "asset": asset, "timestamp": when.isoformat(),
            "from_address": frm, "to_address": to, **extra}


def _triggered(rows, family=""):
    return set(analyse(rows, "me", family)["triggered"])


def test_behaviour_examples_and_counterexamples():
    day = datetime(2030, 1, 1, 10)
    minute = timedelta(minutes=1)
    rapid = [_t("i1", "in", 2, day, "a"), _t("o1", "out", "1.9", day + 12 * minute, "b"),
             _t("i2", "in", 5, day + timedelta(days=1), "c"), _t("o2", "out", "4.8", day + timedelta(days=1) + 20 * minute, "d")]
    assert "rapid_movement" in _triggered(rapid) and "rapid_movement" not in _triggered(rapid[:2])
    split = [_t("i", "in", 1000, day, "a")] + [_t(f"o{n}", "out", 200, day + n * 8 * minute, f"r{n}") for n in range(1, 6)]
    assert "splitting" in _triggered(split) and "splitting" not in _triggered(split[:-1])
    senders = [_t(f"i{n}", "in", "0.1", day + timedelta(hours=n), f"s{n}") for n in range(5)]
    spend = _t("o", "out", "0.49", day + timedelta(hours=8), "x")
    assert "consolidation" in _triggered(senders + [spend]) and "consolidation" not in _triggered(senders[1:] + [spend])
    peel = [_t(f"p{n}", "out", amount, day + timedelta(days=n), f"{n}{amount}")
            for n, pair in enumerate([("0.05", "4.0"), ("0.08", "3.9"), ("0.02", "3.8")]) for amount in pair]
    assert "peel_chain_like" in _triggered(peel, "UTXO")
    sizes = [_t(f"v{n}", "out", amount, day + timedelta(days=n), f"c{n}") for n, amount in enumerate([90, 100, 100, 110, 5000])]
    assert "high_volume" in _triggered(sizes) and "high_volume" not in _triggered(sizes[1:])


def test_assistant_examples():
    day = datetime(2030, 1, 1, 10)

    def found(rows):
        return {f["id"] for f in assistant.analyse(rows, "me", "ethereum")["findings"]}

    dust = [_t(f"d{n}", "in", amount, day, f"s{n}", "USDT") for n, amount in enumerate(["0.005", "0.002", "0.001"])]
    assert "dust_transfers" in found(dust) and "dust_transfers" not in found(dust[:2])
    same = [_t(f"r{n}", "out", 250, day + timedelta(days=n), "x", "USDT") for n in range(3)]
    assert "repeated_transfers" in found(same) and "repeated_transfers" not in found(same[:2])
    splits = [row for n, pair in enumerate([(80, 20), (160, 40), (40, 10)]) for row in
              (_t(f"tx{n}", "out", pair[0], day + timedelta(days=n), "op", "USDT"),
               _t(f"tx{n}", "out", pair[1], day + timedelta(days=n), "co", "USDT"))]
    assert "repeated_payout_ratio" in found(splits) and "repeated_payout_ratio" not in found(splits[:4])
