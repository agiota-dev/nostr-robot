# Robô da cotação do Bitcoin no Nostr

Publica no Nostr, de tempos em tempos, o preço do Bitcoin em reais e dólares,
com a variação de 24h, usando dados da CoinGecko.

```
₿ Bitcoin agora
🇧🇷 R$ 512.345,67
🇺🇸 US$ 98.765,43
📈 +2,35% em 24h (em dólares)
Fonte: CoinGecko
#bitcoin #nostr
```

## Instalação

Você precisa do Python 3.10 ou mais novo.

**Windows (PowerShell)**

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

> Se o PowerShell bloquear o `Activate.ps1`, rode uma vez:
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

**Linux e macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## Uso

```bash
python bot.py --gerar-chave   # cria a identidade do robô (só na primeira vez)
python bot.py --teste         # mostra a mensagem, sem publicar
python bot.py --uma-vez       # publica uma vez e encerra
python bot.py                 # publica a cada INTERVALO_MINUTOS, até Ctrl+C
```

O `--gerar-chave` salva a chave privada (nsec) no `.env` e mostra só a chave
pública (npub). Ele se recusa a rodar se já houver uma chave, ou se o `.env`
não estiver no `.gitignore`.

## Configuração (`.env`)

| Variável            | O que é                                               |
|---------------------|-------------------------------------------------------|
| `NOSTR_NSEC`        | Chave privada do robô (gerada com `--gerar-chave`)    |
| `RELAYS`            | Relays separados por vírgula                          |
| `INTERVALO_MINUTOS` | Minutos entre publicações (padrão: 60)                |
| `COINGECKO_API_KEY` | Opcional. Chave Demo da CoinGecko                     |

## Segurança

- Use uma identidade **só para o robô**, nunca a sua pessoal.
- A nsec fica apenas no `.env`, que está no `.gitignore`. Nunca a compartilhe.
- O robô nunca mostra a nsec no terminal nem em mensagens de erro.

## Como ele lida com erros

- Requisições com timeout de 10 s.
- Falha de rede, erro 429 ou 5xx: até 3 tentativas, esperando 5 s e depois 10 s.
- Preço vazio, zerado ou com mais de 30 minutos: nada é publicado naquele ciclo.
- Ao publicar, mostra quais relays aceitaram e quais recusaram a nota.

## Testes

```bash
python -m pytest
```
k
