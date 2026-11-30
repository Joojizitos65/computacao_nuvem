"""
Radar ENEM - Front-end (Aula 13)

Mudancas em relacao a Aula 8:
  - /historico exige token administrativo (antes era publico: exportacao sem autenticacao)
  - entradas validadas (antes, lista vazia gerava erro 500)
  - logs de erro explicitos
"""

import hmac
import logging
import os

import requests
from flask import Flask, jsonify, request

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [web_app] %(message)s")
log = logging.getLogger("web_app")

app = Flask(__name__)

# Configuracao externa via variaveis de ambiente
CALCULADORA_URL = os.getenv("CALCULADORA_URL", "http://localhost:8001/api/CalculaNota")
CALCULADORA_HEALTH_URL = os.getenv("CALCULADORA_HEALTH_URL", "http://localhost:8001/health")
CALCULADORA_HISTORICO_URL = os.getenv(
    "CALCULADORA_HISTORICO_URL", "http://localhost:8001/api/historico"
)
APP_VERSION = os.getenv("APP_VERSION", "v4")
AMBIENTE = os.getenv("AMBIENTE", "desenvolvimento")
HISTORICO_TOKEN = os.getenv("HISTORICO_TOKEN", "")


def erro(mensagem, codigo):
    log.warning("%s %s -> %s: %s", request.method, request.path, codigo, mensagem)
    return jsonify({"erro": mensagem}), codigo


def notas_validas(notas):
    return (
        isinstance(notas, list)
        and 1 <= len(notas) <= 10
        and all(type(n) in (int, float) and 0 <= n <= 1000 for n in notas)
    )


@app.route("/", methods=["GET"])
def inicio():
    return jsonify({"aplicacao": "Mini Radar ENEM", "versao": APP_VERSION})


@app.route("/health", methods=["GET"])
def health():
    """Health check do front; tambem verifica se a calculadora responde."""
    try:
        calculadora_ok = requests.get(CALCULADORA_HEALTH_URL, timeout=2.0).status_code == 200
    except requests.exceptions.RequestException as exc:
        log.error("Health check da calculadora falhou: %s", exc)
        calculadora_ok = False

    return jsonify({
        "status": "ok" if calculadora_ok else "degradado",
        "servico": "web_app",
        "versao": APP_VERSION,
        "ambiente": AMBIENTE,
        "dependencia_calculadora": "ok" if calculadora_ok else "indisponivel",
    }), 200 if calculadora_ok else 503


@app.route("/exibir_nota", methods=["POST"])
def exibir_nota():
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return erro("Corpo da requisicao deve ser um JSON.", 400)
    if not notas_validas(dados.get("notas")):
        return erro("Informe de 1 a 10 notas entre 0 e 1000.", 422)

    try:
        resposta = requests.post(CALCULADORA_URL, json={"notas": dados["notas"]}, timeout=3.0)
        resposta.raise_for_status()
        resultado = resposta.json()
    except requests.exceptions.Timeout:
        return erro("A calculadora esta com alta demanda. Tente novamente mais tarde.", 503)
    except requests.exceptions.ConnectionError:
        return erro("Calculadora temporariamente indisponivel.", 503)
    except (requests.exceptions.RequestException, ValueError):
        return erro("Resposta invalida da calculadora.", 502)

    return jsonify({
        "mensagem": f"Sua nota de corte e: {resultado['nota_corte_calculada']}",
        "origem": resultado.get("origem"),
        "persistencia": resultado.get("persistencia"),
        "versao": APP_VERSION,
    })


@app.route("/historico", methods=["GET"])
def historico():
    """Rota administrativa: exige o cabecalho X-Admin-Token."""
    if not HISTORICO_TOKEN:
        return erro("Rota nao encontrada.", 404)
    enviado = request.headers.get("X-Admin-Token", "")
    if not hmac.compare_digest(enviado.encode(), HISTORICO_TOKEN.encode()):
        return erro("Nao autorizado.", 401)

    limite = max(1, min(request.args.get("limite", default=10, type=int), 50))
    try:
        r = requests.get(CALCULADORA_HISTORICO_URL, params={"limite": limite}, timeout=3.0)
        r.raise_for_status()
        return jsonify(r.json())
    except (requests.exceptions.RequestException, ValueError):
        return erro("Nao foi possivel obter o historico.", 503)


if __name__ == "__main__":
    # Apenas para desenvolvimento local. No container roda com gunicorn.
    app.run(host="127.0.0.1", port=5000)
