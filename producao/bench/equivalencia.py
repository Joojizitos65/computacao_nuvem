"""Confere se a melhoria nao muda nenhum resultado: compara a analise com e sem a camada analytics.

Executar no container, com ./dados contendo a camada processed e a analytics:
    python /bench/equivalencia.py [quantidade]
"""
import json
import os
import pickle
import random
import subprocess
import sys

import polars as pl
from polars.testing import assert_frame_equal


def sortear(quantidade):
    import main
    opcoes = main.opcoes_formulario()
    sorteio = random.Random(2026)
    casos = []
    for _ in range(quantidade):
        uf = sorteio.choice(opcoes["ufs"])
        perfil = {campo: (sorteio.choice(opcoes[var]) if sorteio.random() < 0.25 else None)
                  for campo, var in [("sexo", "TP_SEXO"), ("cor_raca", "TP_COR_RACA")]}
        casos.append({"area": sorteio.choice(opcoes["areas"]),
                      "nota": float(sorteio.choice([450, 500.5, 620.1, 700, sorteio.randint(300, 950)])),
                      "uf": uf, "municipio": sorteio.choice(main.opcoes_municipios(uf)), "co_escola": None,
                      "idade": sorteio.randint(16, 40), **perfil, "nacionalidade": None,
                      "st_conclusao": None, "ano_concluiu": None, "treineiro": sorteio.random() < 0.2})
    return casos


def calcular(casos):
    import main
    saidas = []
    for caso in casos:
        try:
            saidas.append(("ok", main.analisar(caso)))
        except ValueError as erro:
            saidas.append(("erro", str(erro)))
    return saidas


def comparar(a, b, onde):
    if isinstance(a, pl.DataFrame):
        # a ordem das linhas de um group_by nao e garantida: compara ordenando por todas as colunas
        colunas = [c for c in a.columns if c != "RANK"]
        assert_frame_equal(a.sort(colunas).select(colunas), b.sort(colunas).select(colunas),
                           check_exact=True, check_dtypes=False, categorical_as_str=True)
        if "RANK" in a.columns:
            # municipios empatados na media podem trocar de posicao entre si (o desempate do codigo
            # original depende da ordem do group_by); a sequencia de medias por posicao deve ser igual
            def posicoes(df):
                return df.filter(pl.col("RANK").is_not_null()).sort("AREA", "RANK").select("AREA", "RANK", "MEDIA")
            assert_frame_equal(posicoes(a), posicoes(b), check_exact=True)
    elif isinstance(a, dict):
        assert a.keys() == b.keys(), f"{onde}: chaves diferentes"
        for chave in a:
            comparar(a[chave], b[chave], f"{onde}.{chave}")
    elif isinstance(a, (list, tuple)):
        assert len(a) == len(b), f"{onde}: tamanhos diferentes"
        for i, (x, y) in enumerate(zip(a, b)):
            comparar(x, y, f"{onde}[{i}]")
    else:
        assert a == b, f"{onde}: {a!r} != {b!r}"


if __name__ == "__main__":
    if len(sys.argv) > 2:  # processo filho: calcula em um modo e grava
        with open(sys.argv[1], "rb") as f:
            casos = pickle.load(f)
        with open(sys.argv[2], "wb") as f:
            pickle.dump(calcular(casos), f)
        sys.exit()

    quantidade = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    casos = sortear(quantidade)
    with open("/tmp/casos.pkl", "wb") as f:
        pickle.dump(casos, f)
    saidas = {}
    for nome, modo in (("0", "0"), ("0 de novo", "0"), ("1", "1")):
        subprocess.run([sys.executable, __file__, "/tmp/casos.pkl", f"/tmp/saida{nome}.pkl"],
                       check=True, env={**os.environ, "RADAR_ANALYTICS": modo})
        with open(f"/tmp/saida{nome}.pkl", "rb") as f:
            saidas[nome] = pickle.load(f)

    # controle: o proprio codigo original, executado duas vezes, repete as mesmas posicoes no ranking?
    instaveis = sum(
        a[0] == "ok" and not a[1]["medias_municipio"].sort("AREA", "CO_MUNICIPIO_REF")["RANK"].equals(
            b[1]["medias_municipio"].sort("AREA", "CO_MUNICIPIO_REF")["RANK"])
        for a, b in zip(saidas["0"], saidas["0 de novo"]))

    falhas = []
    for i, (antes, depois) in enumerate(zip(saidas["0"], saidas["1"])):
        try:
            comparar(antes, depois, f"caso{i}")
        except AssertionError as erro:
            falhas.append(f"caso {i}: {str(erro)[:300]}")
    for falha in falhas[:10]:
        print(falha)
    validos = sum(s[0] == "ok" for s in saidas["0"])
    print(json.dumps({"casos": quantidade, "com_resultado": validos,
                      "com_mensagem_de_erro": quantidade - validos, "diferencas": len(falhas),
                      "ranking_instavel_no_original": instaveis}))
    sys.exit(bool(falhas))
