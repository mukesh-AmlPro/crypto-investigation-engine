"""S4.15.04: an ABI event of a control keeps a custom-named control from being reported as not found. Fixture ABIs only."""
from test_contract_forensics import A, chain, check, fn, statuses  # noqa: F401


def event(name):
    return {"type": "event", "name": name, "inputs": [], "anonymous": False}


def test_a_control_event_with_a_custom_function_name_is_unknown_not_absent(chain):  # noqa: F811
    chain["code"][A] = "0x6001"
    chain["abi"][A] = [fn("haltEverything"), fn("jailWallet", "nonpayable", "address"), event("Paused"), event("Blacklisted"),
                       event("Transfer"), fn("transfer", "nonpayable", "address", "uint256")]
    result = check()
    found = statuses(result)
    assert found["pause"] == found["blacklist"] == "unknown"
    assert found["mint"] == found["upgrade"] == "not_found"
    pause = next(r for r in result["controls"] if r["control"] == "pause")
    assert pause["events"] == ["Paused"] and "declares the event Paused" in pause["note"]


def test_without_such_events_a_complete_abi_still_says_not_found(chain):  # noqa: F811
    chain["code"][A] = "0x6001"
    chain["abi"][A] = [fn("haltEverything"), event("Transfer"), event("Approval")]
    found = statuses(check())
    assert found["pause"] == found["blacklist"] == found["mint"] == "not_found"


def test_a_found_function_keeps_its_note_and_lists_no_events(chain):  # noqa: F811
    chain["code"][A] = "0x6001"
    chain["abi"][A] = [fn("pause"), event("Paused")]
    row = next(r for r in check()["controls"] if r["control"] == "pause")
    assert row["status"] == "found" and "events" not in row and "The function exists" in row["note"]


def test_common_custom_control_names_are_found_in_bytecode_without_an_abi(chain):  # noqa: F811
    from test_contract_forensics import push4
    chain["code"][A] = "0x" + push4("setTradingEnabled(bool)", "setBots(address[],bool)", "mintTo(address,uint256)") + "00"
    result = check()
    found = statuses(result)
    assert found["pause"] == found["blacklist"] == found["mint"] == "found"
    rows = {r["control"]: r for r in result["controls"]}
    assert rows["blacklist"]["functions"][0]["signature"] == "setBots(address[],bool)"
    assert all(f["basis"].startswith("bytecode selector") for r in rows.values() for f in r["functions"])
