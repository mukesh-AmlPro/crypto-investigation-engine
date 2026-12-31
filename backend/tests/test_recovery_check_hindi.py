"""S10.15.03: recovery-scam warning signs in Hindi (Latin letters and Devanagari). Invented texts only (TEST FIXTURE)."""
import pytest
from fastapi.testclient import TestClient

from app import public_scam_lists as p
from app.main import app


def signs(text):
    return {s["id"] for s in p.check_offer(text)["signs"]}


@pytest.mark.parametrize("text,expected", [
    ("Aapka paisa pakka wapas milega, bas pehle processing fee jama karo aur OTP batao. Kisi ko mat batana.",
     {"fee_first", "wallet_secret", "guarantee", "pressure"}),
    ("हम आपका पूरा पैसा वापस दिलाएंगे। पहले शुल्क जमा करें और ओटीपी बताएं। आज ही करें।", {"fee_first", "wallet_secret", "guarantee", "pressure"}),
    ("Main cyber cell se hoon, एनीडेस्क install karo aur व्हाट्सएप pe baat karo", {"authority", "remote_access", "chat_only"}),
    ("हैकर आपका ट्रांजैक्शन वापस कर देगा", {"hacker"}),
])
def test_hindi_signs_are_found(text, expected):
    assert expected <= signs(text)


@pytest.mark.parametrize("text", [
    "Hum pehle fee nahi lete. Hum kabhi OTP nahi mangte.",
    "हम कभी ओटीपी नहीं मांगते।",
    "Aaj mausam accha hai aur main ghar par hoon.",
    "मेरा बटुआ खो गया, कृपया मदद करें",
])
def test_denials_and_ordinary_hindi_are_not_flagged(text):
    assert signs(text) == set()


def test_the_public_route_reads_hindi_and_stores_nothing():
    r = TestClient(app).post("/api/v1/public/recovery-check", json={"text": "पहले फीस भेजें, पैसा वापस गारंटी से"})
    assert r.status_code == 200 and {"fee_first", "guarantee"} <= {s["id"] for s in r.json()["signs"]} and r.json()["stored"] is False
