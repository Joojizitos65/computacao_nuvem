"""Itens 9 a 12: experimento de desempenho na rota POST /exibir_nota, em 3 cenarios.

  1. ANTES        : CACHE_ATIVO=false, web_app com 0,5 CPU (padrao do compose)
  2. CACHE        : CACHE_ATIVO=true,  web_app com 0,5 CPU
  3. CACHE + CPU  : CACHE_ATIVO=true,  web_app com 1,0 CPU (WEB_CPUS=1.0)

Carga identica nos tres cenarios: 200 requisicoes, 10 threads, tiradas de 20 conjuntos fixos
de notas (semente 42). Cada cenario faz 1 rodada de aquecimento (descartada) e RODADAS
rodadas medidas, com o Redis esvaziado antes de cada uma. Ao final a stack volta aos padroes
do compose (cache ligado, web_app com 1,0 CPU).

Pre-requisito: stack no ar. Uso:  python Aula13/scripts/fase4_desempenho.py
Saidas: Aula13/evidencias/15_desempenho.txt e 15_desempenho.md
"""
import json
import os
import random
import re
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from comum import API, BASE_URL, RAIZ, WEB, Evidencia, http, rodar

COMPOSE = ["docker", "compose", "-f", "Aula13/docker-compose.yml"]
REDIS = "radar-enem-redis"
RODADAS = 3
TOTAL, THREADS, CONJUNTOS = 200, 10, 20

random.seed(42)
NOTAS = [[round(random.uniform(300, 900), 1) for _ in range(5)] for _ in range(CONJUNTOS)]

# (nome, CACHE_ATIVO, WEB_CPUS)
CENARIOS = [
    ("ANTES (sem cache, web 0,5 CPU)", "false", "0.50"),
    ("CACHE (web 0,5 CPU)", "true", "0.50"),
    ("CACHE + CPU (web 1,0 CPU)", "true", "1.0"),
]


def aplicar(cache_ativo, web_cpus):
    """Recria API e web com a configuracao do cenario e espera a stack ficar saudavel."""
    env = {**os.environ, "CACHE_ATIVO": cache_ativo, "WEB_CPUS": web_cpus}
    p = subprocess.run(COMPOSE + ["up", "-d", "--force-recreate", "--no-deps", "calculadora_api", "web_app"],
                       cwd=RAIZ, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        sys.exit(f"Falha ao recriar os servicos:\n{p.stdout}")
    inicio = time.time()
    while time.time() - inicio < 150:
        if http("/health")[0] == 200:
            time.sleep(5)  # deixa os workers terminarem de iniciar e o proxy reresolver o web_app
            return
        time.sleep(2)
    sys.exit("A stack nao ficou saudavel em 150 s.")


def chamar(i):
    corpo = json.dumps({"notas": NOTAS[i % CONJUNTOS]}).encode()
    req = urllib.request.Request(BASE_URL + "/exibir_nota", data=corpo, method="POST",
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            dados = json.loads(r.read())
            return r.status, (time.perf_counter() - t0) * 1000, dados.get("origem")
    except urllib.error.HTTPError as e:
        return e.code, (time.perf_counter() - t0) * 1000, None
    except Exception:
        return 0, (time.perf_counter() - t0) * 1000, None


def pico_cpu(parar, resultado):
    """Amostra o CPU de web e API enquanto a rodada acontece."""
    while not parar.is_set():
        _, saida = rodar(["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.CPUPerc}}", WEB, API])
        for linha in saida.splitlines():
            m = re.match(r"(\S+)\s+([\d.]+)%", linha)
            if m:
                resultado[m.group(1)] = max(resultado.get(m.group(1), 0.0), float(m.group(2)))


def rodada():
    cpu, parar = {}, threading.Event()
    amostrador = threading.Thread(target=pico_cpu, args=(parar, cpu))
    amostrador.start()
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=THREADS) as ex:
        res = list(ex.map(chamar, range(TOTAL)))
    duracao = time.perf_counter() - t0
    parar.set()
    amostrador.join()
    tempos = sorted(t for _, t, _ in res)
    return {
        "media": statistics.mean(tempos), "p95": tempos[int(len(tempos) * 0.95)],
        "max": tempos[-1], "rps": TOTAL / duracao,
        "erros": sum(1 for s, _, _ in res if s != 200),
        "cache": sum(1 for _, _, o in res if o == "cache") * 100 / TOTAL,
        "cpu_web": cpu.get(WEB, 0.0), "cpu_api": cpu.get(API, 0.0),
    }


def cenario(ev, nome, cache_ativo, web_cpus):
    ev.linha(f"\n## {nome}")
    aplicar(cache_ativo, web_cpus)
    rodar(["docker", "exec", REDIS, "redis-cli", "flushall"])
    rodada()  # aquecimento: descartada
    rodadas = []
    for n in range(1, RODADAS + 1):
        rodar(["docker", "exec", REDIS, "redis-cli", "flushall"])  # cache frio em toda rodada
        r = rodada()
        rodadas.append(r)
        ev.linha(f"Rodada {n}: media {r['media']:.1f} ms | p95 {r['p95']:.1f} ms | max {r['max']:.1f} ms | "
                 f"{r['rps']:.1f} req/s | erros {r['erros']} | origem cache {r['cache']:.0f}% | "
                 f"CPU pico web {r['cpu_web']:.1f}% api {r['cpu_api']:.1f}%")
    return rodadas


def mediana(rodadas, chave):
    return statistics.median(r[chave] for r in rodadas)


def main():
    if http("/health")[0] != 200:
        sys.exit("Stack fora do ar: suba o compose antes (veja o cabecalho do script).")
    ev = Evidencia("15_desempenho.txt", "Experimento de desempenho em POST /exibir_nota (3 cenarios)")
    ev.linha(f"Carga: {TOTAL} requisicoes, {THREADS} threads, {CONJUNTOS} conjuntos de notas distintos; "
             f"1 rodada de aquecimento descartada + {RODADAS} medidas por cenario; "
             "Redis esvaziado antes de cada rodada.")
    resultados = []
    try:
        for nome, cache_ativo, web_cpus in CENARIOS:
            resultados.append((nome, cenario(ev, nome, cache_ativo, web_cpus)))
    finally:
        aplicar("true", "1.0")  # estado padrao do compose (melhoria aplicada)

    tab = Evidencia("15_desempenho.md", "Comparativo (medianas das rodadas medidas)")
    base = resultados[0][1]
    tab.linha("\n| Metrica | " + " | ".join(nome for nome, _ in resultados) + " |")
    tab.linha("|---|" + "---|" * len(resultados))
    for rotulo, chave, un in (("Latencia media", "media", "ms"), ("Latencia p95", "p95", "ms"),
                              ("Latencia maxima", "max", "ms"), ("Vazao", "rps", "req/s"),
                              ("CPU pico web_app", "cpu_web", "%"), ("CPU pico calculadora", "cpu_api", "%")):
        a = mediana(base, chave)
        celulas = []
        for i, (_, rod) in enumerate(resultados):
            v = mediana(rod, chave)
            celulas.append(f"{v:.1f} {un}" if i == 0 else f"{v:.1f} {un} ({(v - a) * 100 / a:+.0f}%)")
        tab.linha(f"| {rotulo} | " + " | ".join(celulas) + " |")
    tab.linha("| Respostas vindas do cache | " + " | ".join(f"{mediana(r, 'cache'):.0f}%" for _, r in resultados) + " |")
    tab.linha("| Erros (nao 200) | " + " | ".join(f"{mediana(r, 'erros'):.0f}" for _, r in resultados) + " |")
    tab.linha("\nVariacao entre parenteses: em relacao ao cenario ANTES.")


if __name__ == "__main__":
    main()
