"""Testes da formatação da mensagem (não acessam a internet nem o Nostr)."""

import pytest

from bot import Cotacao, formatar_numero, montar_mensagem, validar_cotacao

AGORA = 1_800_000_000


def test_numero_no_formato_brasileiro():
    assert formatar_numero(512345.678) == "512.345,68"
    assert formatar_numero(98765.4) == "98.765,40"
    assert formatar_numero(1234567.0) == "1.234.567,00"
    assert formatar_numero(0.5) == "0,50"


def test_mensagem_com_alta():
    msg = montar_mensagem(Cotacao(brl=512345.67, usd=98765.43, variacao_24h=2.345))
    assert msg == (
        "₿ Bitcoin agora\n"
        "🇧🇷 R$ 512.345,67\n"
        "🇺🇸 US$ 98.765,43\n"
        "📈 +2,35% em 24h (em dólares)\n"
        "Fonte: CoinGecko\n"
        "#bitcoin #nostr"
    )


def test_mensagem_com_queda_usa_seta_para_baixo():
    msg = montar_mensagem(Cotacao(brl=500000, usd=90000, variacao_24h=-1.5))
    assert "📉 -1,50% em 24h" in msg
    assert "📈" not in msg


def _resposta(**campos):
    btc = {"brl": 500000.0, "usd": 90000.0, "usd_24h_change": 1.0, "last_updated_at": AGORA - 60}
    btc.update(campos)
    return {"bitcoin": btc}


def test_resposta_valida_vira_cotacao():
    assert validar_cotacao(_resposta(), AGORA) == Cotacao(500000.0, 90000.0, 1.0)


@pytest.mark.parametrize("campos", [
    {"brl": 0},                               # zerado
    {"usd": None},                            # vazio
    {"brl": "500000"},                        # tipo errado
    {"usd_24h_change": None},                 # sem variação
    {"last_updated_at": AGORA - 2 * 3600},    # antigo (2 horas)
])
def test_nunca_aceita_preco_invalido(campos):
    with pytest.raises(ValueError):
        validar_cotacao(_resposta(**campos), AGORA)


def test_resposta_sem_bitcoin_e_recusada():
    with pytest.raises(ValueError):
        validar_cotacao({}, AGORA)
