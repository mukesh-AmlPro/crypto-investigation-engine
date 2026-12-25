"""S8.20: wallets, transactions and websites named in a chat export kept as evidence. TEST FIXTURE chats."""
import json

import pytest

from app import message_evidence
from app.db import connect
from app.message_evidence import compare, fingerprint, messages, read
from test_case_bundle import ADDR, MATE, TX, _as, client  # noqa: F401

EVM = "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"
CHAT = (f"12/05/2025, 14:03 - Test Seller: send to {ADDR}\nor on ETH {EVM}\n12/05/2025, 14:05 - Test Buyer: paid https://www.Fake-Exchange.example/pay?id=1, see {TX}\n"
        f"13/05/2025, 09:00 - Test Seller: again {EVM.lower()}\n13/05/2025, 09:01 - Messages are encrypted\n")


def test_whatsapp_messages_keep_their_number_time_and_text():
    d = read(CHAT)
    assert (d["format"], d["message_count"]) == ("whatsapp", 4)
    got = {(c["kind"], c["reference"]): c for c in d["candidates"]}
    assert set(got) == {("wallet", ADDR), ("wallet", EVM), ("website", "fake-exchange.example"), ("transaction", TX), ("wallet", TX)}  # 64 characters can also be a NEAR account
    evm = got["wallet", EVM]
    assert evm["messages"] == 2 and [p["number"] for p in evm["places"]] == [1, 3] and evm["networks"][0] == "ethereum"
    assert evm["places"][0]["time_as_written"] == "12/05/2025, 14:03" and evm["places"][0]["sender_as_written"] == "Test Seller"


@pytest.mark.parametrize("line", ["[12/05/25, 2:03:22 PM] A: hi", "\u200e[2025-05-12, 14:03] A: hi", "12.05.25, 14:03 - A: hi", "5/12/25, 2:03\u202fPM - A: hi"])
def test_other_export_styles(line):
    kind, items = messages(line + "\n" + line)
    assert kind == "whatsapp" and [i[1:] for i in items] == [("A", "hi")] * 2


def test_telegram_and_plain_text():
    chat = {"messages": [{"date": "2025-05-12T14:03:00", "from": "T", "text": ["pay ", {"type": "code", "text": ADDR}, {"type": "text_link", "text": "here", "href": "https://bad.example/x"}]}, "x", {"text": None}]}
    d = read(json.dumps(chat))
    assert d["format"] == "telegram" and d["message_count"] == 2
    assert [(c["kind"], c["reference"]) for c in d["candidates"]] == [("website", "bad.example"), ("wallet", ADDR)]
    plain = read(f"note\nhxxps://bad[.]example/login\n{ADDR}")
    assert plain["format"] == "text" and [c["places"][0]["number"] for c in plain["candidates"]] == [2, 3]
    assert read('{"messages": broken')["format"] == "text" and read("")["candidates"] == []


def test_limits_are_stated(monkeypatch):
    monkeypatch.setattr(message_evidence, "MAX_CANDIDATES", 1)
    monkeypatch.setattr(message_evidence, "MAX_MESSAGES", 3)
    d = read(f"{ADDR}\n{EVM}\n{ADDR}\n{TX}")
    assert len(d["candidates"]) == 1 and d["candidates"][0]["messages"] == 2 and d["mentions_not_listed"] == 1
    assert (d["messages_read"], d["message_count"]) == (3, 4)


def test_only_the_case_team_reads_an_intact_text_file(client, monkeypatch, tmp_path):  # noqa: F811
    cid = client.post("/api/v1/cases", json={"title": "Chat case"}).json()["id"]

    def add(name, data):
        r = client.post(f"/api/v1/cases/{cid}/evidence/files", files={"file": (name, data)})
        assert r.status_code == 201, r.text
        return r.json()["id"]
    chat, picture = add("chat.txt", CHAT.encode()), add("p.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)
    url = f"/api/v1/cases/{cid}/evidence/files/"
    d = client.get(url + chat + "/mentions").json()
    assert d["filename"] == "chat.txt" and len(d["candidates"]) == 5
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM audit_log WHERE action='evidence.text_read'").fetchone()[0] == 1
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='case_links'").fetchone() or not db.execute("SELECT 1 FROM case_links WHERE case_id=?", (cid,)).fetchone()
    assert client.get(url + picture + "/mentions").status_code == 415
    later = add("later.txt", CHAT.replace("again", "changed").encode())
    both = client.get(f"{url}{chat}/compare/{later}").json()
    assert both["changed_count"] == 1 and both["first"]["filename"] == "chat.txt" and both["same"] == 3
    assert client.get(f"{url}{chat}/compare/{chat}").status_code == 422 and client.get(f"{url}{chat}/compare/none").status_code == 404
    with connect() as db:
        db.execute("UPDATE evidence_files SET sha256=? WHERE id=?", ("0" * 64, chat))
        db.commit()
    assert client.get(url + chat + "/mentions").status_code == 409
    _as(monkeypatch, MATE)
    assert client.get(url + chat + "/mentions").status_code in (403, 404)


def test_two_exports_show_what_was_deleted_edited_and_added():
    line = "12/05/2025, 14:0{} - A: {}\n".format
    first = "".join(line(i, t) for i, t in enumerate(["hello", "pay 5", "pay here", "ok", "bye"]))
    second = "".join(line(i, t) for i, t in ((0, "hello"), (1, "pay 6"), (3, "ok"), (4, "bye"), (5, "new"), (5, "new")))
    d = compare(first, second)
    assert (d["same"], d["changed_count"]) == (3, 1) and [d["changed"][0][x]["excerpt"] for x in ("first", "second")] == ["pay 5", "pay 6"]
    gone, added = d["only_first"], d["only_second"]
    assert (gone["count"], gone["inside_shared_part"], gone["messages"][0]["excerpt"], gone["messages"][0]["number"]) == (1, 1, "pay here", 3)
    assert (added["count"], added["inside_shared_part"]) == (2, 0)
    assert gone["messages"][0]["fingerprint"] == fingerprint(("12/05/2025, 14:02", "A", "pay here"))
    with pytest.raises(message_evidence.HTTPException):
        compare(first, "just text")


def test_a_place_carries_the_fingerprint_of_its_message():
    place = read(CHAT)["candidates"][0]["places"][0]
    assert place["fingerprint"] == fingerprint(messages(CHAT)[1][0])
    broken = json.dumps({"messages": [{"from": "\ud800", "text": "\ud800 " + ADDR}]})
    json.dumps(read(broken), ensure_ascii=False).encode()
