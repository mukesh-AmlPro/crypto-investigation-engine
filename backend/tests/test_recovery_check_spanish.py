"""S10.15.03: recovery-scam warning signs in Spanish. Invented texts only (TEST FIXTURE)."""
import pytest

from app import public_scam_lists as p


def signs(text):
    return {s["id"] for s in p.check_offer(text)["signs"]}


@pytest.mark.parametrize("text,expected", [
    ("Le garantizamos el 100% recuperado. Debe pagar primero una comisión de liberación y enviarnos su frase semilla. Actúe ahora y no le diga a nadie.",
     {"fee_first", "guarantee", "wallet_secret", "pressure"}),
    ("Soy agente de la Policía Nacional, necesitamos acceso remoto. Podemos revertir la transacción.", {"authority", "remote_access", "hacker"}),
    ("Hay un impuesto de retiro y debe validar su billetera hoy.", {"fee_first", "wallet_secret"}),
])
def test_spanish_signs_are_found(text, expected):
    assert expected <= signs(text)


@pytest.mark.parametrize("text", ["Nunca pedimos una comisión por adelantado. No comparta su contraseña con nadie.", "Hoy hace buen tiempo en Madrid."])
def test_denials_and_ordinary_spanish_are_not_flagged(text):
    assert signs(text) == set()


@pytest.mark.parametrize("text,expected", [
    ("Recuperação 100% garantida. Pague primeiro uma taxa de liberação e envie sua frase semente. Aja agora e não conte a ninguém.",
     {"fee_first", "guarantee", "wallet_secret"}),
    ("Sou da Polícia Federal, precisamos de acesso remoto para reverter a transação.", {"authority", "remote_access", "hacker"}),
])
def test_portuguese_signs_are_found(text, expected):
    assert expected <= signs(text)


@pytest.mark.parametrize("text", ["Nunca pedimos taxa antecipadamente. Não compartilhe sua senha com ninguém.", "Hoje está um dia bonito em Lisboa."])
def test_denials_and_ordinary_portuguese_are_not_flagged(text):
    assert signs(text) == set()
