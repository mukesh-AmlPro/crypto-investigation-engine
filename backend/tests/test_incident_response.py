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


def test_stated_incident_kind_adds_its_first_hours_steps(client):  # S8.15.01
    from app.incident_response import CHECKLIST, EMERGENCY
    from datetime import date
    for kind, steps in EMERGENCY.items():
        cid = client.post("/api/v1/cases", json={"title": "Incident " + kind}).json()["id"]
        before = date.today().isoformat()
        assert client.post(f"/api/v1/cases/{cid}/incident-setup", json={"incident_kind": kind}).json()["tasks_created"] == len(CHECKLIST) + len(steps)
        s = client.get(f"/api/v1/cases/{cid}/incident-status").json()
        assert s["total"] == len(CHECKLIST) + len(steps)
        urgent = [t for t in s["checklist"] if t["title"].startswith("First hours:")]
        assert {t["title"] for t in urgent} == set(steps) and all(before <= t["due_date"] <= date.today().isoformat() for t in urgent)
    cid = client.post("/api/v1/cases", json={"title": "Bad kind"}).json()["id"]
    assert client.post(f"/api/v1/cases/{cid}/incident-setup", json={"incident_kind": "other"}).status_code == 422


def test_steps_fit_a_task_title_and_never_ask_for_secrets():
    from app.incident_response import EMERGENCY
    for step in (s for steps in EMERGENCY.values() for s in steps):
        assert len(step) <= 300 and "share" not in step.lower() and "send us" not in step.lower()
