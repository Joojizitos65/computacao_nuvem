# teste_carga_obs.py - Rajada concorrente mista (200 requisicoes / 10 threads)
# Base: script do roteiro, com as rotas do Mini Radar ENEM (inclui POST validos e invalidos).
import json
import statistics
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE_URL = "http://127.0.0.1:5000"  # troque pela URL publica do grupo
NOTAS = {"notas": [720.5, 680.0, 810.2, 640.8, 780.0]}
ROTAS = [  # (metodo, rota, corpo)
    ("GET", "/health", None),
    ("GET", "/", None),
    ("POST", "/exibir_nota", NOTAS),                # rota principal (2xx)
    ("GET", "/rota-inexistente-404", None),         # 404
    ("POST", "/exibir_nota", {"notas": []}),        # 422
    ("GET", "/historico", None),                    # 401 (sem token)
]


def chamar(i):
    metodo, rota, corpo = ROTAS[i % len(ROTAS)]
    dados = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(BASE_URL + rota, data=dados, method=metodo,
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            r.read()
            return (r.status, (time.perf_counter() - t0) * 1000)
    except urllib.error.HTTPError as e:
        return (e.code, (time.perf_counter() - t0) * 1000)
    except Exception:
        return (0, (time.perf_counter() - t0) * 1000)


def executar(total=200, threads=10):
    with ThreadPoolExecutor(max_workers=threads) as ex:
        resultados = list(ex.map(chamar, range(total)))
    status_count = {}
    tempos = sorted(t for _, t in resultados)
    for code, _ in resultados:
        status_count[code] = status_count.get(code, 0) + 1
    return {
        "status": status_count,
        "media": statistics.mean(tempos),
        "p95": tempos[int(len(tempos) * 0.95)],
        "max": max(tempos),
    }


def formatar(r):
    return (f"Status HTTP: {r['status']}\n"
            f"Media: {r['media']:.1f} ms | p95: {r['p95']:.1f} ms | Max: {r['max']:.1f} ms")


if __name__ == "__main__":
    print(formatar(executar()))
