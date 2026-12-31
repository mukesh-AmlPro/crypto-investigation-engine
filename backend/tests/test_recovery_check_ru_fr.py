"""S10.15.03: recovery-scam warning signs in Russian and French. Invented texts only (TEST FIXTURE)."""
import pytest

from app import public_scam_lists as p


def signs(text):
    return {s["id"] for s in p.check_offer(text)["signs"]}


@pytest.mark.parametrize("text,expected", [
    ("Мы гарантируем возврат. Сначала оплатите комиссию за вывод и пришлите сид-фразу. Срочно, никому не говорите.",
     {"fee_first", "wallet_secret", "guarantee", "pressure"}),
    ("Я следователь полиции, нужен удалённый доступ, мы можем отменить транзакцию.", {"authority", "remote_access", "hacker"}),
    ("Récupération garantie. Payez d'abord les frais de déblocage et envoyez votre phrase de récupération. Agissez maintenant.",
     {"fee_first", "wallet_secret", "guarantee", "pressure"}),
    ("Je suis de la gendarmerie, il faut un accès à distance pour annuler la transaction.", {"authority", "remote_access", "hacker"}),
])
def test_signs_are_found(text, expected):
    assert expected <= signs(text)


@pytest.mark.parametrize("text", [
    "Мы никогда не просим оплатить комиссию. Не сообщайте никому пароль.", "Сегодня хорошая погода в Москве.",
    "Nous ne demandons jamais de frais à l'avance. Ne communiquez jamais votre mot de passe.", "Il fait beau à Paris aujourd'hui.",
])
def test_denials_and_ordinary_text_are_not_flagged(text):
    assert signs(text) == set()
