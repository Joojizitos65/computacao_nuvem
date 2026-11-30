"""Mede o caminho critico do app em um processo novo (itens 9, 10 e 12).

Consulta representativa: main.analisar(), que calcula a posicao do candidato (percentil no
grupo INSE, na UF e no Brasil), o recorte por perfil e as medias regionais.

Executar dentro do container, com o diretorio atual contendo ./dados:
    python /bench/medir.py
Saida: uma linha JSON com tempos (s) e pico de memoria (MiB).
"""
import json
import resource
import time

inicio = time.perf_counter()
import main  # noqa: E402


def cronometrar(funcao, *args):
    t0 = time.perf_counter()
    resultado = funcao(*args)
    return resultado, time.perf_counter() - t0


def pico_mib():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


tempos = {"importar": time.perf_counter() - inicio}
opcoes, tempos["opcoes_formulario"] = cronometrar(main.opcoes_formulario)
_, tempos["carregar_base"] = cronometrar(main._df_nivel)
memoria_apos_carga = pico_mib()

# Tres candidatos diferentes (sem cache entre eles no nivel do main)
CASOS = [
    ("Santa Catarina", "Palhoça", "Matemática", 650.0, 19),
    ("São Paulo", "Campinas", "Redação", 800.0, 17),
    ("Bahia", "Salvador", "Linguagens", 520.0, 24),
]
analises = []
for uf, cidade, area, nota, idade in CASOS:
    municipio = next(r for r in main.opcoes_municipios(uf) if r.startswith(cidade + " ("))
    nome_area = next((a for a in opcoes["areas"] if a.lower().startswith(area[:5].lower())), opcoes["areas"][0])
    entrada = {"area": nome_area, "nota": nota, "uf": uf, "municipio": municipio, "co_escola": None,
               "idade": idade, "sexo": None, "cor_raca": None, "nacionalidade": None,
               "st_conclusao": None, "ano_concluiu": None, "treineiro": False}
    resultado, segundos = cronometrar(main.analisar, entrada)
    analises.append({"uf": uf, "area": nome_area, "segundos": segundos,
                     "percentil": resultado["posicao"]["percentil_usuario"],
                     "grupo": resultado["posicao"]["tamanho_grupo"],
                     "nivel": resultado["posicao"]["nivel_inse"]})

primeira_resposta = tempos["importar"] + tempos["opcoes_formulario"] + tempos["carregar_base"] + analises[0]["segundos"]
print(json.dumps({
    "linhas_base": main._df_nivel().height,
    "tempos_s": {k: round(v, 3) for k, v in tempos.items()},
    "analises": [{**a, "segundos": round(a["segundos"], 3)} for a in analises],
    "analise_media_s": round(sum(a["segundos"] for a in analises) / len(analises), 3),
    "primeira_resposta_s": round(primeira_resposta, 3),
    "memoria_apos_carga_mib": round(memoria_apos_carga),
    "pico_memoria_mib": round(pico_mib()),
}, ensure_ascii=False))
