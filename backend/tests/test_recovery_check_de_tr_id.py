"""S10.15.03: recovery-scam warning signs in German, Turkish and Indonesian. Invented texts only (TEST FIXTURE)."""
import pytest

from app import public_scam_lists as p


def signs(text):
    return {s["id"] for s in p.check_offer(text)["signs"]}


@pytest.mark.parametrize("text,expected", [
    ("Rückholung garantiert. Zahlen Sie zuerst eine Freigabegebühr und senden Sie uns Ihre Seed-Phrase. Sagen Sie niemandem etwas.",
     {"fee_first", "wallet_secret", "guarantee", "pressure"}),
    ("Ich bin von der Polizei, wir brauchen Fernzugriff, um die Transaktion rückgängig machen zu können.", {"authority", "remote_access", "hacker"}),
    ("Paranız garantili geri gelecek. Önce bir ücret ödeyin ve kurtarma ifadesini gönderin. Hemen, kimseye söylemeyin.",
     {"fee_first", "wallet_secret", "guarantee", "pressure"}),
    ("Emniyet siber suçlar biriminden arıyorum, uzaktan erişim gerekiyor.", {"authority", "remote_access"}),
    ("Dana Anda dijamin kembali. Bayar dulu biaya pencairan dan kirimkan frasa pemulihan Anda. Segera, jangan beritahu siapa pun.",
     {"fee_first", "wallet_secret", "guarantee", "pressure"}),
    ("Saya dari Bareskrim Polri, perlu akses jarak jauh untuk membatalkan transaksi.", {"authority", "remote_access", "hacker"}),
])
def test_signs_are_found(text, expected):
    assert expected <= signs(text)


@pytest.mark.parametrize("text", [
    "Wir verlangen niemals eine Gebühr. Teilen Sie nie Ihr Passwort.", "Heute ist schönes Wetter in Berlin.",
    "Önce ücret istemeyiz. Şifrenizi kimseyle paylaşmayın.", "Bugün İstanbul'da hava güzel.",
    "Kami tidak pernah meminta biaya administrasi. Jangan berikan kata sandi kepada siapa pun.", "Hari ini cuaca cerah di Jakarta.",
])
def test_denials_and_ordinary_text_are_not_flagged(text):
    assert signs(text) == set()
