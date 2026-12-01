"""Pipeline de dados da producao (somente biblioteca padrao; precisa de Docker).

  python producao/dados.py preparar    baixa os microdados do INEP e gera as camadas
                                       raw -> processed -> analytics no volume radar-dados
  python producao/dados.py empacotar   gera producao/pacote/radar-dados-2023.tar.gz
                                       (so o que o app precisa; e tambem o backup dos dados)
  python producao/dados.py carregar [volume]
                                       restaura o pacote (padrao: radar-prod-dados)
"""
import hashlib
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PACOTE = RAIZ / "producao" / "pacote"
ARQUIVO = "radar-dados-2023.tar.gz"
ANO = "dados/dados_2023"
ITENS = [f"{ANO}/analytics", f"{ANO}/INSE_ESCOLAS_2023.parquet",
         f"{ANO}/INSE_MUNICIPIOS_2023.parquet", f"{ANO}/DICIONARIO_2023.json"]
IMAGEM_UTIL = "radar-enem-etl:1"


def docker(*args):
    subprocess.run(["docker", *args], check=True)


def preparar():
    docker("build", "-q", "-t", IMAGEM_UTIL, str(RAIZ / "producao" / "etl"))
    docker("build", "-q", "-t", "radar-enem-app:v5", "-f", str(RAIZ / "producao" / "Dockerfile.radar"), str(RAIZ))
    docker("run", "--rm", "-v", f"{RAIZ / 'radar-enem'}:/app:ro", "-v", "radar-dados:/dados", IMAGEM_UTIL)
    docker("run", "--rm", "--user", "0", "-v", "radar-dados:/srv", "-e", "PYTHONPATH=/app", "-w", "/srv",
           "radar-enem-app:v5", "python", "/app/analytics.py", "2023")


def empacotar():
    PACOTE.mkdir(exist_ok=True)
    docker("build", "-q", "-t", IMAGEM_UTIL, str(RAIZ / "producao" / "etl"))
    docker("run", "--rm", "-v", "radar-dados:/dados:ro", "-v", f"{PACOTE}:/pacote", IMAGEM_UTIL,
           "tar", "-czf", f"/pacote/{ARQUIVO}", "-C", "/dados", *ITENS)
    conteudo = (PACOTE / ARQUIVO).read_bytes()
    soma = hashlib.sha256(conteudo).hexdigest()
    (PACOTE / f"{ARQUIVO}.sha256").write_text(f"{soma}  {ARQUIVO}\n", encoding="ascii", newline="\n")
    print(f"{PACOTE / ARQUIVO}: {len(conteudo) / 1024 / 1024:.1f} MB\nsha256 {soma}")


def carregar(volume="radar-prod-dados"):
    arquivo = PACOTE / ARQUIVO
    esperado = (PACOTE / f"{ARQUIVO}.sha256").read_text(encoding="ascii").split()[0]
    obtido = hashlib.sha256(arquivo.read_bytes()).hexdigest()
    if obtido != esperado:
        sys.exit(f"Pacote corrompido: sha256 {obtido} diferente do esperado {esperado}")
    docker("build", "-q", "-t", IMAGEM_UTIL, str(RAIZ / "producao" / "etl"))
    docker("run", "--rm", "-v", f"{volume}:/destino", "-v", f"{PACOTE}:/pacote:ro", IMAGEM_UTIL,
           "sh", "-c", f"tar -xzf /pacote/{ARQUIVO} -C /tmp && rm -rf /destino/* "
                       "&& cp -r /tmp/dados/. /destino/ && ls -R /destino")
    print(f"Volume {volume} restaurado e verificado.")


if __name__ == "__main__":
    comandos = {"preparar": preparar, "empacotar": empacotar, "carregar": carregar}
    args = sys.argv[1:]
    if not args or args[0] not in comandos or len(args) > (2 if args[0] == "carregar" else 1):
        sys.exit(__doc__)
    comandos[args[0]](*args[1:])
