"""Item 8 (SPOF): derruba um componente por vez e registra o efeito pelo proxy.

Pre-requisito: stack no ar (docker compose -f Aula13/docker-compose.yml up -d --build).
Uso:  python Aula13/scripts/fase3_spof.py
Saida: Aula13/evidencias/14_spof_testes.txt
Cada componente e religado ao final do seu teste, mesmo que algo falhe.
"""
import json
import random
import sys
import time
import urllib.error
import urllib.request

from comum import API, BANCO, BASE_URL, PROXY, WEB, Evidencia, http, rodar

REDIS = "radar-enem-redis"
ESPERA_APOS_PARAR = 4      # segundos para o efeito aparecer
LIMITE_RECUPERACAO = 120   # segundos para o /health voltar a 200

# (container, descricao, resultado esperado)
TESTES = [
    (REDIS, "Redis (cache)", "/health 200; calculo continua, sem cache"),
    (BANCO, "PostgreSQL", "/health 200; calculo continua, historico nao grava"),
    (API, "calculadora_api", "/health 503 (dependencia_calculadora: indisponivel)"),
    (WEB, "web_app", "/health 502 ou 504 pelo proxy"),
]


def calcular():
    """POST com notas aleatorias (evita acertar o cache). Devolve (status, corpo)."""
    notas = [round(random.uniform(300, 900), 1) for _ in range(5)]
    req = urllib.request.Request(
        BASE_URL + "/exibir_nota", data=json.dumps({"notas": notas}).encode(),
        method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, r.read().decode(errors="replace")[:200]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:200]
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"


def aguardar_saude():
    inicio = time.time()
    while time.time() - inicio < LIMITE_RECUPERACAO:
        if http("/health")[0] == 200:
            return round(time.time() - inicio, 1)
        time.sleep(2)
    return None


def main():
    if http("/health")[0] != 200:
        sys.exit("Stack fora do ar: suba o compose antes (veja o cabecalho do script).")

    ev = Evidencia("14_spof_testes.txt", "Teste de falha por componente (item 8)")
    resumo = []
    for container, nome, esperado in TESTES:
        ev.linha(f"\n## {nome} ({container})")
        ev.linha(f"Esperado: {esperado}")
        codigo, saida = rodar(["docker", "stop", container])
        ev.linha(f"$ docker stop {container} -> codigo {codigo}")
        if codigo != 0:
            ev.linha(saida)
            resumo.append((nome, "falha ao parar", "-"))
            continue
        try:
            time.sleep(ESPERA_APOS_PARAR)
            s_health, corpo_health = http("/health")
            s_calc, corpo_calc = calcular()
            ev.linha(f"GET /health          -> HTTP {s_health}: {corpo_health[:200]!r}")
            ev.linha(f"POST /exibir_nota    -> HTTP {s_calc}: {corpo_calc!r}")
        finally:
            rodar(["docker", "start", container])
            tempo = aguardar_saude()
        ev.linha(f"Recuperacao: /health voltou a 200 em {tempo} s" if tempo is not None
                 else f"ATENCAO: /health nao voltou a 200 em {LIMITE_RECUPERACAO} s")
        resumo.append((nome, f"{s_health} / {s_calc}", f"{tempo} s" if tempo is not None else "nao voltou"))

    ev.linha("\n## Resumo")
    ev.linha("| Componente parado | /health / calculo | Tempo para voltar |")
    ev.linha("|---|---|---|")
    for nome, codigos, tempo in resumo:
        ev.linha(f"| {nome} | {codigos} | {tempo} |")


if __name__ == "__main__":
    main()
