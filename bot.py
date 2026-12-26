"""Robô que publica a cotação do Bitcoin no Nostr.

Uso:
    python bot.py --gerar-chave   cria a identidade do robô (salva a nsec no .env)
    python bot.py --teste         mostra a mensagem, sem publicar
    python bot.py --uma-vez       publica uma vez e encerra
    python bot.py                 publica a cada INTERVALO_MINUTOS, até Ctrl+C
"""

import argparse
import asyncio
import os
import sys
import time
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import httpx
from dotenv import dotenv_values, load_dotenv, set_key
from nostr_sdk import Client, EventBuilder, Keys, Kind, RelayUrl, Tag

ARQUIVO_ENV = Path(__file__).with_name(".env")
URL_COINGECKO = "https://api.coingecko.com/api/v3/simple/price"
RELAYS_PADRAO = "wss://relay.damus.io,wss://nos.lol"
TENTATIVAS = 3
IDADE_MAXIMA_SEGUNDOS = 30 * 60  # preço com mais de 30 min é "antigo": não publicamos


# ---------------------------------------------------------------------------
# 1. Cotação: buscar, validar e formatar
# ---------------------------------------------------------------------------

@dataclass
class Cotacao:
    brl: float
    usd: float
    variacao_24h: float  # em %, calculada pela CoinGecko sobre o preço em dólar


def validar_cotacao(dados: dict, agora: float) -> Cotacao:
    """Transforma a resposta da API em Cotacao, ou levanta erro.

    Por quê: é melhor não publicar nada do que publicar um preço vazio,
    zerado ou desatualizado.
    """
    btc = dados.get("bitcoin") or {}
    brl, usd = btc.get("brl"), btc.get("usd")
    variacao = btc.get("usd_24h_change")
    atualizado = btc.get("last_updated_at")

    for nome, valor in [("brl", brl), ("usd", usd)]:
        if not isinstance(valor, (int, float)) or valor <= 0:
            raise ValueError(f"preço em {nome.upper()} inválido: {valor!r}")
    if not isinstance(variacao, (int, float)):
        raise ValueError("variação de 24h ausente")
    if not isinstance(atualizado, (int, float)) or agora - atualizado > IDADE_MAXIMA_SEGUNDOS:
        raise ValueError("preço desatualizado")
    return Cotacao(float(brl), float(usd), float(variacao))


async def buscar_cotacao() -> Cotacao:
    """Consulta a CoinGecko, tentando de novo em falha de rede ou erro 429."""
    params = {
        "ids": "bitcoin",
        "vs_currencies": "brl,usd",
        "include_24hr_change": "true",
        "include_last_updated_at": "true",  # para recusar preço antigo
    }
    # A chave é opcional: com ela usamos o plano Demo; sem ela, o acesso público.
    cabecalhos = {}
    if chave := os.getenv("COINGECKO_API_KEY", "").strip():
        cabecalhos["x-cg-demo-api-key"] = chave

    async with httpx.AsyncClient(timeout=10) as http:  # timeout: nunca travar para sempre
        for tentativa in range(1, TENTATIVAS + 1):
            try:
                resposta = await http.get(URL_COINGECKO, params=params, headers=cabecalhos)
                # 429 (limite de requisições) e 5xx (servidor) são temporários: vale repetir.
                temporario = resposta.status_code == 429 or resposta.status_code >= 500
                if not temporario:
                    resposta.raise_for_status()  # outros erros (ex.: 401) não adianta repetir
                    return validar_cotacao(resposta.json(), agora=time.time())
                motivo = f"HTTP {resposta.status_code}"
            except httpx.TransportError as erro:  # timeout, sem internet, DNS...
                motivo = type(erro).__name__
            if tentativa == TENTATIVAS:
                raise RuntimeError(f"CoinGecko indisponível após {TENTATIVAS} tentativas ({motivo})")
            espera = 5 * 2 ** (tentativa - 1)  # espera crescente: 5s, 10s...
            print(f"  ⚠️  CoinGecko falhou ({motivo}); nova tentativa em {espera}s")
            await asyncio.sleep(espera)


def formatar_numero(valor: float) -> str:
    """1234567.8 -> '1.234.567,80' (formato brasileiro)."""
    # O Python formata no padrão americano (1,234.80); trocamos os separadores.
    return f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def montar_mensagem(c: Cotacao) -> str:
    seta = "📈" if c.variacao_24h >= 0 else "📉"
    variacao = f"{c.variacao_24h:+.2f}".replace(".", ",")
    return (
        "₿ Bitcoin agora\n"
        f"🇧🇷 R$ {formatar_numero(c.brl)}\n"
        f"🇺🇸 US$ {formatar_numero(c.usd)}\n"
        f"{seta} {variacao}% em 24h (em dólares)\n"
        "Fonte: CoinGecko\n"
        "#bitcoin #nostr"
    )


# ---------------------------------------------------------------------------
# 2. Nostr: identidade e publicação
# ---------------------------------------------------------------------------

def carregar_chaves() -> Keys:
    nsec = os.getenv("NOSTR_NSEC", "").strip()
    if not nsec:
        sys.exit("NOSTR_NSEC não está no .env. Rode: python bot.py --gerar-chave")
    try:
        return Keys.parse(nsec)
    except Exception:
        # Não repassamos o erro original: ele poderia conter a própria chave.
        sys.exit("NOSTR_NSEC inválida no .env.")


def gerar_chave() -> None:
    # Nunca sobrescrever: perder a nsec é perder a identidade do robô para sempre.
    if os.getenv("NOSTR_NSEC") or dotenv_values(ARQUIVO_ENV).get("NOSTR_NSEC"):
        sys.exit("Já existe uma NOSTR_NSEC configurada. Nada foi alterado.")
    gitignore = ARQUIVO_ENV.with_name(".gitignore")
    if not gitignore.exists() or ".env" not in gitignore.read_text(encoding="utf-8").split():
        sys.exit("Adicione .env ao .gitignore antes de gerar a chave.")

    chaves = Keys.generate()
    ARQUIVO_ENV.touch(mode=0o600, exist_ok=True)  # só o dono lê (Linux/macOS)
    set_key(ARQUIVO_ENV, "NOSTR_NSEC", chaves.secret_key().to_bech32())
    # Mostramos só a npub (pública). A nsec fica apenas no .env.
    print("Identidade criada e salva no .env.")
    print("npub do robô:", chaves.public_key().to_bech32())


async def publicar(chaves: Keys, relays: list[str], mensagem: str) -> None:
    cliente = Client()
    for url in relays:
        await cliente.add_relay(RelayUrl.parse(url))
    await cliente.connect(and_wait=timedelta(seconds=10))
    try:
        # kind 1 = nota de texto. As tags "t" fazem as hashtags serem pesquisáveis.
        evento = (
            EventBuilder(Kind(1), mensagem)
            .tags([Tag.hashtag("bitcoin"), Tag.hashtag("nostr")])
            .finalize(chaves)  # assinatura local: a nsec nunca sai do computador
        )
        resultado = await cliente.send_event(evento)
        print(f"  Nota {evento.id().to_bech32()}")
        for url in resultado.success:
            print(f"  ✅ aceitou: {url}")
        for url, motivo in resultado.failed.items():
            print(f"  ❌ recusou: {url} ({motivo})")
    finally:
        await cliente.shutdown()


# ---------------------------------------------------------------------------
# 3. Execução
# ---------------------------------------------------------------------------

async def ciclo(chaves: Keys | None, relays: list[str]) -> None:
    """Um ciclo completo. Erros são registrados e o robô segue para o próximo."""
    print(time.strftime("[%d/%m %H:%M:%S]"), "Buscando cotação...")
    try:
        mensagem = montar_mensagem(await buscar_cotacao())
    except Exception as erro:
        print(f"  ⛔ Sem cotação válida, nada publicado: {erro}")
        return
    print(mensagem)
    if chaves is None:  # modo --teste
        print("  (modo teste: nada foi publicado)")
        return
    try:
        await publicar(chaves, relays, mensagem)
    except Exception as erro:
        print(f"  ⛔ Falha ao publicar: {type(erro).__name__}")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Robô da cotação do Bitcoin no Nostr")
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--gerar-chave", action="store_true", help="cria a identidade do robô")
    modo.add_argument("--teste", action="store_true", help="mostra a mensagem sem publicar")
    modo.add_argument("--uma-vez", action="store_true", help="publica uma vez e encerra")
    args = parser.parse_args()

    load_dotenv(ARQUIVO_ENV)
    if args.gerar_chave:
        return gerar_chave()

    relays = [r.strip() for r in os.getenv("RELAYS", RELAYS_PADRAO).split(",") if r.strip()]
    if args.teste:
        return await ciclo(None, relays)

    chaves = carregar_chaves()
    if args.uma_vez:
        return await ciclo(chaves, relays)

    intervalo = float(os.getenv("INTERVALO_MINUTOS", "60"))
    print(f"Publicando a cada {intervalo:g} min. Ctrl+C para parar.")
    while True:
        await ciclo(chaves, relays)
        await asyncio.sleep(intervalo * 60)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nRobô encerrado.")
