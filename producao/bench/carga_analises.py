"""Carga no calculo (caminho critico): 60 analises, 4 em paralelo, com algumas entradas invalidas.

Executar no container, com ./dados contendo a camada analytics:
    python /bench/carga_analises.py
"""
import json
import random
import resource
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import main

opcoes = main.opcoes_formulario()
main._df_nivel()  # aquece a base, como em um servidor ja em uso
sorteio = random.Random(11)
casos = []
for i in range(60):
    uf = sorteio.choice(opcoes["ufs"])
    municipio = sorteio.choice(main.opcoes_municipios(uf))
    if i % 15 == 7:
        municipio = "Municipio Inexistente"  # entrada invalida: deve gerar log de erro
    casos.append({"area": sorteio.choice(opcoes["areas"]), "nota": float(sorteio.randint(350, 900)),
                  "uf": uf, "municipio": municipio, "co_escola": None, "idade": sorteio.randint(16, 35),
                  "sexo": None, "cor_raca": None, "nacionalidade": None, "st_conclusao": None,
                  "ano_concluiu": None, "treineiro": False})


def executar(caso):
    inicio = time.perf_counter()
    try:
        main.analisar(caso)
        ok = True
    except ValueError:
        ok = False
    return ok, (time.perf_counter() - inicio) * 1000


inicio = time.perf_counter()
with ThreadPoolExecutor(max_workers=4) as executor:
    resultados = list(executor.map(executar, casos))
duracao = time.perf_counter() - inicio
tempos = sorted(t for ok, t in resultados if ok)
print("RESUMO " + json.dumps({
    "analises": len(casos), "paralelas": 4, "sucesso": len(tempos), "recusadas": len(casos) - len(tempos),
    "duracao_total_s": round(duracao, 2), "analises_por_segundo": round(len(casos) / duracao, 1),
    "media_ms": round(statistics.mean(tempos)), "p95_ms": round(tempos[int(len(tempos) * 0.95)]),
    "max_ms": round(tempos[-1]),
    "pico_memoria_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
}))
