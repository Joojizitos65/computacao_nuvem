"""Evidencias da stack de producao (itens 1 a 7 e 16 a 18). Requer a stack no ar.

  python producao/coletar.py seguranca            itens 1 a 4
  python producao/coletar.py carga                item 5
  python producao/coletar.py falha injetar        itens 5 e 6 (sabotador)
  python producao/coletar.py falha investigar     plantonista: coleta evidencias e inicia o MTTR
  python producao/coletar.py falha recuperar rede|despausar|iniciar
  python producao/coletar.py restauracao          item 17: restaura o backup em um volume de teste
  python producao/coletar.py rollback             item 16: volta a imagem anterior e retorna
  python producao/coletar.py recursos             item 18: lista os recursos existentes (nao apaga)
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

PRODUCAO = Path(__file__).resolve().parent
RAIZ = PRODUCAO.parent
sys.path.insert(0, str(RAIZ / "Aula13" / "scripts"))
sys.path.insert(0, str(RAIZ / "Aula13"))

import comum  # noqa: E402

comum.EVIDENCIAS = PRODUCAO / "evidencias"
comum.BASE_URL = "http://127.0.0.1:8080"

import caos  # noqa: E402
import fase1  # noqa: E402
import teste_carga_obs as carga  # noqa: E402
from comum import Evidencia, http, rodar  # noqa: E402

PROXY, APP = "radar-prod-proxy", "radar-prod-app"
REDE_APP = "radar-prod_app-net"
IMAGEM = "radar-enem-app:v5"
COMPOSE = ["docker", "compose", "-f", str(PRODUCAO / "docker-compose.yml")]
STATS = ["docker", "stats", "--no-stream", "--format",
         "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.NetIO}}"]

# O exercicio de caos da Aula 13, apontado para esta stack
caos.WEB, caos.PROXY, caos.REDE_FRONT = APP, PROXY, REDE_APP
caos.ESTADO = PRODUCAO / ".caos_estado.json"
caos.FALHAS = {
    "A": ("Queda de rede: app desconectado da app-net", ["docker", "network", "disconnect", REDE_APP, APP]),
    "B": ("Congelamento: container do app pausado", ["docker", "pause", APP]),
    "C": ("Parada: container do app interrompido", ["docker", "stop", APP]),
}
caos.ACOES.update({
    # --alias e obrigatorio: o proxy resolve o nome "app"
    "rede": ["docker", "network", "connect", "--alias", "app", REDE_APP, APP],
    "despausar": ["docker", "unpause", APP],
    "iniciar": ["docker", "start", APP],
})


def seguranca():
    resumo = []
    fase1.auditar_historico()
    fase1.prova_de_fogo()
    resumo += fase1.resumo

    ev = Evidencia("03_env_protegido.txt", "Protecao de arquivos .env")
    codigo, _ = ev.comando(["git", "check-ignore", "-v", "producao/.env"])
    _, rastreados = ev.comando(["git", "ls-files", "*.env", ".env"])
    resumo.append(f"[{'OK' if codigo == 0 and not rastreados else 'FALHA'}] .env ignorado e nao versionado")

    ev = Evidencia("04_portas_e_redes.txt", "Portas publicadas e redes")
    ev.comando(["docker", "ps", "--filter", "name=radar-prod", "--format",
                "table {{.Names}}\t{{.Status}}\t{{.Ports}}"])
    for rede in ("radar-prod_public-net", "radar-prod_app-net"):
        ev.comando(["docker", "network", "inspect", rede, "--format",
                    "{{.Name}} | Internal={{.Internal}} | containers: {{range .Containers}}{{.Name}} {{end}}"])
    ev.linha("\nTeste de conexao a partir do host (127.0.0.1):")
    ok = True
    for porta, nome, deve_abrir in ((8501, "Streamlit direto", False), (8080, "Proxy", True)):
        with socket.socket() as s:
            s.settimeout(2)
            aberto = s.connect_ex(("127.0.0.1", porta)) == 0
        ok &= aberto == deve_abrir
        estado = ("ABERTO (esperado)" if aberto else "BLOQUEADO (FALHA)") if deve_abrir else (
            "ABERTO (FALHA!)" if aberto else "BLOQUEADO (OK)")
        ev.linha(f"  {porta:<5} {nome:<18} {estado}")
    resumo.append(f"[{'OK' if ok else 'FALHA'}] somente o proxy acessivel")

    ev = Evidencia("05_isolamento_dados.txt", "Isolamento dos dados e do container")
    ev.comando(["docker", "inspect", "--format",
                "{{range .Mounts}}{{.Name}} -> {{.Destination}} | gravavel={{.RW}}{{end}}", APP])
    c1, s1 = ev.comando(["docker", "exec", APP, "touch", "/app/dados/teste"])
    c2, s2 = ev.comando(["docker", "exec", APP, "touch", "/app/teste"])
    _, uid = ev.comando(["docker", "exec", APP, "id"])
    _, arquivos = ev.comando(["docker", "exec", APP, "find", "/app/dados", "-type", "f"])
    c3, _ = ev.comando(["docker", "exec", APP, "curl", "-sS", "-m", "6", "-o", "/dev/null",
                        "https://example.com"], "saida para a internet a partir do app (esperado: falhar)")
    ok = ("Read-only" in s1 and "Read-only" in s2 and "uid=0" not in uid and c3 != 0
          and "MICRODADOS" not in arquivos)
    resumo.append(f"[{'OK' if ok else 'FALHA'}] dados somente leitura, sem root, sem saida, sem microdados")

    ev = Evidencia("06_imagem_docker.txt", "Auditoria de camadas da imagem")
    _, historico = rodar(["docker", "history", "--no-trunc", "--format", "{{.CreatedBy}}", IMAGEM])
    _, config = rodar(["docker", "image", "inspect", "--format", "{{json .Config.Env}}", IMAGEM])
    import re
    historico, config = (re.sub(r'GPG_KEY=[^\s"]+', "GPG_KEY=<chave publica>", t) for t in (historico, config))
    suspeitas = [l for l in historico.splitlines() + [config]
                 if re.search(r"(?i)(password|secret|token|api_key)\s*=", l)]
    ev.linha(f"Config.Env: {config}")
    ev.linha(f"Linhas com atribuicao de senha, segredo ou token no historico: {suspeitas or 'nenhuma'}")
    ev.comando(["docker", "run", "--rm", "--entrypoint", "find", IMAGEM, "/app", "-name", "*.env", "-o",
                "-name", "*.parquet", "-o", "-name", "*.pem"], "arquivos .env, .parquet ou .pem na imagem")
    resumo.append(f"[{'OK' if not suspeitas else 'FALHA'}] sem segredos na imagem")

    ev = Evidencia("07_rotas.txt", "Auditoria de rotas (OWASP API1)")
    ok = True
    for rota, esperado, nota in (
            ("/", 200, "aplicacao"), ("/health", 200, "saude"),
            ("/_stcore/metrics", 404, "metricas internas bloqueadas"),
            ("/.env", 404, "arquivo oculto"), ("/main.py", 404, "codigo"),
            ("/dados/dados_2023/analytics/base.parquet", 404, "dados")):
        status, _ = http(rota)
        ok &= status == esperado
        ev.linha(f"GET {rota:<44} ({nota}): HTTP {status}, esperado {esperado} -> "
                 f"{'OK' if status == esperado else 'FALHA'}")
    resumo.append(f"[{'OK' if ok else 'FALHA'}] rotas internas bloqueadas")

    ev = Evidencia("00_resumo_seguranca.txt", "Resumo: seguranca")
    for linha in resumo:
        ev.linha(linha)


def executar_carga():
    ev = Evidencia("20_carga_http.txt", "Rajada HTTP: 200 requisicoes / 10 threads")
    ev.linha("\n## Repouso")
    ev.comando(STATS + [PROXY, APP])
    carga.BASE_URL = comum.BASE_URL
    carga.ROTAS = [("GET", "/health", None), ("GET", "/", None), ("GET", "/_stcore/host-config", None),
                   ("GET", "/_stcore/metrics", None), ("GET", "/.env", None)]
    rodadas, parar = [], threading.Event()

    def gerar():
        while not parar.is_set():
            rodadas.append(carga.executar())

    gerador = threading.Thread(target=gerar)
    gerador.start()
    time.sleep(0.5)
    ev.linha("\n## Durante a rajada")
    try:
        for _ in range(3):
            ev.comando(STATS + [PROXY, APP])
    finally:
        parar.set()
        gerador.join()
    ev.linha("\nPrimeira rajada:")
    ev.linha(carga.formatar(rodadas[0]))
    ev.linha(f"Rajadas repetidas durante a coleta: {len(rodadas)}")

    ev = Evidencia("21_carga_analises.txt", "Carga no calculo: 60 analises, 4 em paralelo")
    nome = "radar-carga-analises"
    cmd = ["docker", "run", "--rm", "--name", nome, "--cpus", "1.5", "--memory", "1280m",
           "-v", "radar-prod-dados:/srv/dados:ro", "-v", f"{PRODUCAO / 'bench'}:/bench:ro",
           "-e", "PYTHONPATH=/app", "-w", "/srv", IMAGEM, "python", "/bench/carga_analises.py"]
    # saida em arquivo: um PIPE nao lido enche o buffer e trava o container
    amostras, limite = [], time.time() + 300
    with tempfile.TemporaryFile() as registro:
        processo = subprocess.Popen(cmd, stdout=registro, stderr=subprocess.STDOUT)
        while processo.poll() is None and time.time() < limite:
            codigo, saida = rodar(STATS + [nome])
            if codigo == 0 and nome in saida:
                amostras.append(saida.splitlines()[-1])
        if processo.poll() is None:
            rodar(["docker", "stop", nome])
            processo.wait(timeout=60)
        registro.seek(0)
        saida = registro.read().decode("utf-8", errors="replace")
    ev.linha("$ python /bench/carga_analises.py (limites iguais aos do app: 1,5 CPU e 1280 MiB)")
    ev.linha(f"\n## docker stats durante a carga ({len(amostras)} amostras)")
    for linha in amostras:
        ev.linha(linha)
    linhas = saida.splitlines()
    ev.linha("\n## Logs de sucesso (amostra)")
    for linha in [l for l in linhas if "analise ok" in l][:8]:
        ev.linha(linha)
    ev.linha("\n## Logs de erro")
    for linha in [l for l in linhas if "analise recusada" in l or "ERROR" in l]:
        ev.linha(linha)
    ev.linha("\n" + next((l for l in linhas if l.startswith("RESUMO")), f"sem resumo; saida:\n{saida[-1500:]}"))
    ev.linha(f"[codigo de saida: {processo.returncode}]")

    ev = Evidencia("22_logs_proxy.txt", "Logs reais do proxy: sucesso e erro")
    _, tudo = rodar(["docker", "logs", "--since", "3m", PROXY])
    for titulo, padrao in (("sucesso (2xx)", '" 200 '), ("erro (4xx)", '" 404 ')):
        ev.linha(f"\n## Amostra de {titulo}")
        for linha in [l for l in tudo.splitlines() if padrao in l][-8:]:
            ev.linha(linha[:200])


def restauracao():
    volume = "radar-teste-restauracao"
    ev = Evidencia("40_backup_restauracao.txt", "Backup e restauracao dos dados")
    ev.comando([sys.executable, str(PRODUCAO / "dados.py"), "empacotar"], "python producao/dados.py empacotar")
    inicio = time.time()
    codigo, _ = ev.comando([sys.executable, str(PRODUCAO / "dados.py"), "carregar", volume],
                           f"python producao/dados.py carregar {volume}")
    ev.linha(f"Tempo de restauracao: {time.time() - inicio:.0f} s")
    medir = ["docker", "run", "--rm", "-v", f"{PRODUCAO / 'bench'}:/bench:ro", "-e", "PYTHONPATH=/app",
             "-w", "/srv"]
    resultados = {}
    for nome in ("radar-prod-dados", volume):
        _, saida = rodar(medir + ["-v", f"{nome}:/srv/dados:ro", IMAGEM, "python", "/bench/medir.py"])
        dados = json.loads(saida.splitlines()[-1])
        resultados[nome] = [(a["percentil"], a["grupo"], a["nivel"]) for a in dados["analises"]]
        ev.linha(f"\n{nome}: linhas={dados['linhas_base']} resultados={resultados[nome]}")
    iguais = resultados["radar-prod-dados"] == resultados[volume]
    ev.linha(f"\nRestauracao equivalente a producao: {'SIM' if codigo == 0 and iguais else 'NAO'}")
    ev.comando(["docker", "volume", "rm", volume], f"docker volume rm {volume}  (volume criado so para o teste)")


def rollback():
    ev = Evidencia("41_rollback.txt", "Rollback para a imagem anterior e retorno")
    for versao in ("v5", "depois", "v5"):
        os.environ["APP_VERSION"] = versao
        ev.linha(f"\n### APP_VERSION={versao}")
        inicio = time.time()
        ev.comando(COMPOSE + ["up", "-d", "--no-build", "--wait", "--wait-timeout", "120"],
                   f"APP_VERSION={versao} docker compose up -d --no-build --wait")
        ev.linha(f"Tempo ate ficar saudavel: {time.time() - inicio:.0f} s")
        ev.comando(["docker", "inspect", "--format", "imagem em execucao: {{.Config.Image}}", APP])
        status, _ = http("/health")
        ev.linha(f"GET /health -> HTTP {status}")


def recursos():
    ev = Evidencia("50_recursos.txt", "Recursos existentes (apenas listagem)")
    ev.comando(["docker", "ps", "-a", "--format", "table {{.Names}}\t{{.Status}}\t{{.Image}}"])
    ev.comando(["docker", "volume", "ls"])
    ev.comando(["docker", "image", "ls", "--format", "table {{.Repository}}\t{{.Tag}}\t{{.Size}}"])
    ev.comando(["docker", "system", "df"])


if __name__ == "__main__":
    args = sys.argv[1:]
    simples = {"seguranca": seguranca, "carga": executar_carga, "restauracao": restauracao,
               "rollback": rollback, "recursos": recursos}
    if len(args) == 1 and args[0] in simples:
        simples[args[0]]()
    elif args[:1] == ["falha"] and args[1:] == ["injetar"]:
        caos.injetar()
    elif args[:1] == ["falha"] and args[1:] == ["investigar"]:
        caos.investigar()
    elif args[:2] == ["falha", "recuperar"] and len(args) == 3 and args[2] in caos.ACOES:
        caos.recuperar(args[2])
    else:
        sys.exit(__doc__)
