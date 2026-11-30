"""Funcoes compartilhadas pelos scripts de evidencia (somente biblioteca padrao)."""
import datetime
import re
import shlex
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

AULA = Path(__file__).resolve().parents[1]
RAIZ = AULA.parent
EVIDENCIAS = AULA / "evidencias"
BASE_URL = "http://127.0.0.1:5000"

PROXY = "radar-proxy"
WEB = "radar-enem-web"
API = "radar-enem-calculadora"
BANCO = "radar-enem-postgres"
REDE_FRONT = "radar-enem_frontend-net"

for fluxo in (sys.stdout, sys.stderr):
    fluxo.reconfigure(encoding="utf-8", errors="replace")


def rodar(cmd, timeout=300):
    """Executa um comando e devolve (codigo, saida). Nunca levanta excecao."""
    try:
        p = subprocess.run(cmd, cwd=RAIZ, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout)
        # remove os codigos de cor do terminal para as evidencias ficarem legiveis
        return p.returncode, re.sub(r"\x1b\[[0-9;]*m", "", p.stdout).rstrip()
    except FileNotFoundError:
        return 127, f"comando nao encontrado: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "tempo esgotado"


def http(rota, metodo="GET", cabecalhos=None, timeout=6):
    """Devolve (status, corpo). Status 0 = sem resposta."""
    req = urllib.request.Request(BASE_URL + rota, method=metodo, headers=cabecalhos or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"


def ler_env():
    arquivo = AULA / ".env"
    if not arquivo.exists():
        return {}
    linhas = arquivo.read_text(encoding="utf-8-sig").splitlines()
    return dict(l.split("=", 1) for l in linhas if "=" in l and not l.startswith("#"))


class Evidencia:
    """Escreve na tela e em evidencias/<nome>, com data e hora."""

    def __init__(self, nome, titulo, anexar=False):
        EVIDENCIAS.mkdir(exist_ok=True)
        self.arquivo = (EVIDENCIAS / nome).open("a" if anexar else "w", encoding="utf-8")
        self.linha(f"=== {titulo} ===")
        self.linha(f"Data/hora: {datetime.datetime.now().astimezone().isoformat(timespec='seconds')}")

    def linha(self, texto=""):
        print(texto)
        self.arquivo.write(texto + "\n")
        self.arquivo.flush()

    def comando(self, cmd, rotulo=None):
        self.linha()
        self.linha("$ " + (rotulo or shlex.join(cmd)))
        codigo, saida = rodar(cmd)
        self.linha(saida)
        self.linha(f"[codigo de saida: {codigo}]")
        return codigo, saida
