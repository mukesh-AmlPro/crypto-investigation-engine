"""S11.9.02: the bell shows support answers not read yet and, to the Super Admin, requests waiting. TEST FIXTURE users and texts."""
from test_case_bundle import OWNER
from test_case_management import client  # noqa: F401
from test_support_desk import ADMIN, ADMIN_URL, OUTSIDER, STRANGER, URL, be, send

NOTICES = URL + "/notices"


def test_an_answer_is_a_notice_until_the_person_reads_their_requests(client):  # noqa: F811
    rid = send(client).json()["id"]
    assert client.get(NOTICES).json() == {"answers": [], "answer_count": 0, "more": False, "waiting": None}
    be(ADMIN)
    assert client.get(NOTICES).json()["waiting"] == 1
    client.post(f"{ADMIN_URL}/{rid}/answer", json={"body": "Choose more hops."})
    assert client.get(NOTICES).json()["waiting"] == 0  # answered: nothing waits any more
    be(OWNER)
    notice = client.get(NOTICES).json()
    assert notice["answer_count"] == 1 and notice["answers"][0]["id"] == rid and notice["answers"][0]["subject"] == "Trace stops"
    listed = client.get(URL).json()["items"]
    assert listed[0]["new_answer"] is True
    assert client.get(NOTICES).json()["answer_count"] == 0  # reading the list marks it seen
    assert client.get(URL).json()["items"][0]["new_answer"] is False
    client.post(f"{URL}/{rid}/messages", json={"body": "one more question"})
    be(ADMIN)
    client.post(f"{ADMIN_URL}/{rid}/answer", json={"body": "Second answer."})
    be(OWNER)
    assert client.get(NOTICES).json()["answer_count"] == 1  # a later answer is new again


def test_notices_never_cross_people_or_organisations(client):  # noqa: F811
    rid = send(client).json()["id"]
    be(ADMIN)
    client.post(f"{ADMIN_URL}/{rid}/answer", json={"body": "Answer for the owner only."})
    for other in (STRANGER, OUTSIDER):
        be(other)
        notice = client.get(NOTICES).json()
        assert notice["answers"] == [] and "Trace stops" not in str(notice)
    be(OUTSIDER)  # a Super Admin of another organisation sees no waiting request of this one
    assert client.get(NOTICES).json()["waiting"] == 0
    be(STRANGER)
    client.get(URL)  # reading one's own list never marks another person's answer as seen
    be(OWNER)
    assert client.get(NOTICES).json()["answer_count"] == 1
