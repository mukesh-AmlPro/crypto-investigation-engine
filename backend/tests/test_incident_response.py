"""S8.15 incident and victim response setup."""
from test_case_management import client  # noqa: F401  (fixture)

DEST = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"


def test_setup_links_checklist_and_status(client):
    cid = client.post("/api/v1/cases", json={"title": "Victim incident"}).json()["id"]
    r = client.post(f"/api/v1/cases/{cid}/incident-setup", json={
        "loss_transactions": [{"network": "bitcoin", "reference": "a" * 64}],
        "destination_addresses": [{"network": "bitcoin", "reference": DEST}, {"network": "bitcoin", "reference": "not-a-real-address"}]})
    assert r.status_code == 201 and r.json()["linked"] == 2 and len(r.json()["rejected"]) == 1 and r.json()["tasks_created"] == 7
    assert client.post(f"/api/v1/cases/{cid}/incident-setup", json={}).status_code == 409
    s = client.get(f"/api/v1/cases/{cid}/incident-status").json()
    assert s["total"] == 7 and s["done"] == 0 and s["destinations"][0]["reference"] == DEST
