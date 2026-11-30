"""Desafio 2.1 (item 5): docker stats em repouso x sob rajada, latencia e logs.

Uso:  python Aula13/scripts/fase2_carga.py
"""
import re
import sys
import threading
import time

from comum import AULA, API, BANCO, PROXY, WEB, Evidencia, http, rodar

sys.path.insert(0, str(AULA))
import teste_carga_obs as carga  # noqa: E402

CONTAINERS = [PROXY, WEB, API, BANCO]


def coletar(ev):
    codigo, saida = ev.comando(["docker", "stats", "--no-stream", "--format",
                                "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.NetIO}}",
                                *CONTAINERS])
    dados = {}
    if codigo == 0:
        for linha in saida.splitlines()[1:]:
            partes = [p.strip() for p in re.split(r"\t|\s{2,}", linha) if p.strip()]
            if len(partes) == 4:
                dados[partes[0]] = {"cpu": float(partes[1].rstrip("%")),
                                    "mem": partes[2], "net": partes[3]}
    return dados


def main():
    status, corpo = http("/health")
    if status != 200:
        sys.exit(f"Aplicacao indisponivel (HTTP {status}): {corpo}")

    ev = Evidencia("08_stats_repouso_e_carga.txt", "docker stats: repouso x rajada")
    ev.linha("\n## Linha de base (sem carga)")
    time.sleep(5)
    repouso = coletar(ev)

    ev.linha("\n## Durante a rajada")
    rodadas, parar = [], threading.Event()

    def gerar():
        while not parar.is_set():
            rodadas.append(carga.executar())

    gerador = threading.Thread(target=gerar)
    gerador.start()
    time.sleep(0.5)
    try:
        amostras = [coletar(ev) for _ in range(4)]
    finally:
        parar.set()
        gerador.join()

    primeira = rodadas[0]
    saida = Evidencia("09_resultado_carga.txt", "teste_carga_obs.py (primeira rajada de 200 reqs)")
    saida.linha(carga.formatar(primeira))
    saida.linha(f"Rajadas de 200 repetidas enquanto o docker stats era coletado: {len(rodadas)}")

    grupos = {"2xx": 0, "4xx": 0, "5xx": 0, "sem resposta": 0}
    for codigo, qtd in primeira["status"].items():
        grupos["sem resposta" if codigo == 0 else f"{codigo // 100}xx"] += qtd

    tabela = Evidencia("10_tabela_metricas.md", "Registro comparativo")
    tabela.linha("\n| Container | Metrica | Repouso | Durante rajada (pico) |")
    tabela.linha("|---|---|---|---|")
    for nome in CONTAINERS:
        base = repouso.get(nome)
        durante = [a[nome] for a in amostras if nome in a]
        if not base or not durante:
            tabela.linha(f"| {nome} | sem dados | - | - |")
            continue
        pico = max(durante, key=lambda d: d["cpu"])
        tabela.linha(f"| {nome} | CPU | {base['cpu']:.2f}% | {pico['cpu']:.2f}% |")
        tabela.linha(f"| {nome} | Memoria | {base['mem']} | {pico['mem']} |")
        tabela.linha(f"| {nome} | NET I/O | {base['net']} | {durante[-1]['net']} |")
    tabela.linha(f"\nLatencia media / p95: {primeira['media']:.1f} ms / {primeira['p95']:.1f} ms")
    tabela.linha("HTTP 2xx / 4xx / 5xx / sem resposta: "
                 f"{grupos['2xx']} / {grupos['4xx']} / {grupos['5xx']} / {grupos['sem resposta']}")

    logs = Evidencia("11_logs.txt", "Logs reais de sucesso e de erro")
    logs.comando(["docker", "logs", "--tail", "50", WEB])
    logs.comando(["docker", "logs", "--tail", "20", PROXY])
    logs.comando(["docker", "logs", "--tail", "15", API])
    _, tudo = rodar(["docker", "logs", "--since", "5m", WEB])
    acessos = [l for l in tudo.splitlines() if '" ' in l]
    for titulo, padrao in (("sucesso (2xx)", r'" 2\d\d '), ("erro (4xx/5xx)", r'" [45]\d\d ')):
        logs.linha(f"\n## Amostra de requisicoes com {titulo}")
        for linha in [l for l in acessos if re.search(padrao, l)][-10:]:
            logs.linha(linha)


if __name__ == "__main__":
    main()
