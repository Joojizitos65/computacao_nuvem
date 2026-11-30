"""Fase 1 (itens 1 a 4): segredos, rede/portas, imagem, IAM no banco e anti-BOLA.

Uso, a partir de qualquer pasta:  python Aula13/scripts/fase1.py
Requer: stack no ar (docker compose up -d --build) e Docker em execucao.
"""
import re
import shutil
import socket

from comum import AULA, API, BANCO, RAIZ, Evidencia, http, ler_env, rodar

resumo = []


def registrar(nome, ok, detalhe=""):
    estado = {True: "OK", False: "FALHA", None: "VERIFICAR"}[ok]
    resumo.append(f"[{estado}] {nome} {detalhe}".rstrip())


def gitleaks(*args):
    if shutil.which("gitleaks"):
        return ["gitleaks", *args, "--source", str(RAIZ)]
    return ["docker", "run", "--rm", "-v", f"{RAIZ}:/repo",
            "zricethezav/gitleaks:latest", *args, "--source=/repo"]


def auditar_historico():
    ev = Evidencia("01_gitleaks_historico.txt", "Varredura do historico Git (todos os commits)")
    codigo, saida = ev.comando(gitleaks("detect", "--verbose", "--redact", "--log-opts=--all"))
    if codigo == 0:
        registrar("gitleaks no historico", True, "(nenhum vazamento pelas regras)")
    elif "leaks found" in saida:
        registrar("gitleaks no historico", False, "(achados: ver 01_gitleaks_historico.txt)")
    else:
        registrar("gitleaks no historico", None, "(o comando nao terminou)")


def prova_de_fogo():
    ev = Evidencia("02_precommit_bloqueio.txt", "Teste do pre-commit com chave ficticia")
    if rodar(["git", "diff", "--cached", "--quiet"])[0] != 0:
        ev.linha("Ha arquivos preparados para commit. Rode 'git status', limpe o stage e repita.")
        registrar("pre-commit", None, "(stage nao estava limpo)")
        return
    ev.comando(["git", "config", "core.hooksPath", ".githooks"])
    arquivo = RAIZ / "teste_vazamento.txt"
    # Montada em partes para que este script nao contenha o padrao completo
    arquivo.write_text("AWS_SECRET=" + "AKIA" + "IOSFODNN7EXAMPLE" + "\n", encoding="utf-8")
    antes = rodar(["git", "rev-parse", "HEAD"])[1]
    try:
        ev.comando(["git", "add", "teste_vazamento.txt"])
        codigo, saida = ev.comando(["git", "commit", "-m", "teste segredo"])
        if rodar(["git", "rev-parse", "HEAD"])[1] != antes:
            ev.linha("RESULTADO: FALHA - o commit passou. Desfazendo.")
            ev.comando(["git", "reset", "--soft", antes])
            registrar("pre-commit", False, "(commit com segredo passou)")
        elif codigo != 0 and "leaks found" in saida:
            ev.linha("RESULTADO: BLOQUEADO (OK)")
            registrar("pre-commit", True, "(commit bloqueado pelo gitleaks)")
        else:
            ev.linha("RESULTADO: INCONCLUSIVO - o commit falhou, mas nao por deteccao de segredo.")
            registrar("pre-commit", None, "(ver 02_precommit_bloqueio.txt)")
    finally:
        ev.comando(["git", "reset", "-q", "HEAD", "--", "teste_vazamento.txt"])
        arquivo.unlink(missing_ok=True)
        ev.linha("Arquivo de teste removido.")


def checar_env():
    ev = Evidencia("03_env_protegido.txt", "Protecao do .env")
    codigo, _ = ev.comando(["git", "check-ignore", "-v", "Aula13/.env"])
    _, rastreados = ev.comando(["git", "ls-files", "*.env", ".env"])
    registrar(".env ignorado e nao versionado", codigo == 0 and not rastreados)


def portas_e_redes():
    ev = Evidencia("04_portas_e_redes.txt", "Portas publicadas e isolamento de redes")
    ev.comando(["docker", "ps", "--format", "table {{.Names}}\t{{.Status}}\t{{.Ports}}"])
    ev.comando(["docker", "network", "ls"])
    for rede in ("public-net", "frontend-net", "app-net", "backend-net"):
        ev.comando(["docker", "network", "inspect", f"radar-enem_{rede}", "--format",
                    "{{.Name}} | Internal={{.Internal}} | containers: "
                    "{{range .Containers}}{{.Name}} {{end}}"])
    ev.linha("\nTeste de conexao a partir do host (127.0.0.1):")
    alvos = [(5432, "PostgreSQL", False), (6379, "Redis", False), (9000, "MinIO API", False),
             (9001, "MinIO console", False), (8001, "Calculadora", False), (5000, "Proxy web", True)]
    tudo_ok = True
    for porta, nome, deve_abrir in alvos:
        with socket.socket() as s:
            s.settimeout(2)
            aberto = s.connect_ex(("127.0.0.1", porta)) == 0
        ok = aberto == deve_abrir
        tudo_ok = tudo_ok and ok
        if deve_abrir:
            texto = "ABERTO (esperado)" if aberto else "BLOQUEADO (FALHA: a aplicacao esta fora)"
        else:
            texto = "ABERTO (FALHA!)" if aberto else "BLOQUEADO (OK)"
        ev.linha(f"  {porta:<5} {nome:<15} {texto}")
    registrar("isolamento de portas", tudo_ok)


def camadas_das_imagens():
    ev = Evidencia("05_imagem_docker.txt", "Auditoria de camadas das imagens")
    env = ler_env()
    segredos = {k: v for k, v in env.items() if v and ("PASSWORD" in k or "TOKEN" in k)}
    vazados, analisadas = set(), 0
    versao = env.get("APP_VERSION") or "v4"
    for imagem in (f"radar-enem-web:{versao}", f"radar-enem-calculadora:{versao}"):
        c1, historico = rodar(["docker", "history", "--no-trunc", "--format", "{{.CreatedBy}}", imagem])
        c2, config = rodar(["docker", "image", "inspect", "--format", "{{json .Config.Env}}", imagem])
        if c1 or c2:
            ev.linha(f"\n{imagem}: nao foi possivel inspecionar\n{historico}")
            continue
        analisadas += 1
        # GPG_KEY e a chave PUBLICA da imagem oficial do Python; mascarada para
        # nao ser confundida com segredo quando a evidencia for commitada
        historico, config = (re.sub(r'GPG_KEY=[^\s"]+', "GPG_KEY=<chave publica>", t)
                             for t in (historico, config))
        ev.linha(f"\n--- {imagem} | linhas do historico com pass|secret|key|token|env ---")
        termos = ("pass", "secret", "key", "token", "env")
        for linha in historico.splitlines():
            if any(t in linha.lower() for t in termos):
                ev.linha("  " + linha[:200])
        ev.linha(f"Config.Env: {config}")
        vazados |= {k for k, v in segredos.items() if v in historico or v in config}
    ev.linha(f"\nValores sensiveis do .env comparados: {len(segredos)}")
    ev.linha(f"Encontrados nas imagens: {sorted(vazados) or 'nenhum'}")
    registrar("segredos nas imagens", None if analisadas < 2 or not segredos else not vazados)


def permissoes_no_banco():
    ev = Evidencia("06_iam_banco.txt", "Menor privilegio da conta de servico radar_backend")
    casos = [
        ("SELECT count(*) FROM analytics.estatisticas_area;", True),
        ("SELECT count(*) FROM app.resultados;", True),
        ("DELETE FROM app.resultados;", False),
        ("UPDATE app.resultados SET versao = 'x';", False),
        ("DROP TABLE app.resultados;", False),
        ("DELETE FROM analytics.estatisticas_area;", False),
        ("CREATE TABLE app.invasao (i int);", False),
    ]
    tudo_ok = True
    for sql, permitido in casos:
        cmd = ["docker", "exec", BANCO, "sh", "-c",
               'psql -v ON_ERROR_STOP=1 -h 127.0.0.1 -U radar_backend -d "$POSTGRES_DB" -c "$0"', sql]
        codigo, saida = ev.comando(cmd, f"[radar_backend] {sql}")
        negado = "permission denied" in saida or "must be owner" in saida
        ok = codigo == 0 if permitido else (codigo != 0 and negado)
        ev.linha(f"Esperado: {'PERMITIDO' if permitido else 'NEGADO'} -> {'OK' if ok else 'FALHA'}")
        tudo_ok = tudo_ok and ok
    codigo, saida = ev.comando(["docker", "exec", API, "touch", "/app/teste_escrita"])
    somente_leitura = codigo != 0 and "Read-only file system" in saida
    ev.linha(f"Escrita em disco no container da API: {'NEGADA (OK)' if somente_leitura else 'FALHA'}")
    registrar("menor privilegio (banco e disco)", tudo_ok and somente_leitura)


def anti_bola():
    ev = Evidencia("07_anti_bola.txt", "Auditoria de rotas (OWASP API1)")
    token = ler_env().get("HISTORICO_TOKEN", "")
    casos = [
        ("/health", {}, 200, "publica"),
        ("/historico", {}, 401, "sem token"),
        ("/historico", {"X-Admin-Token": "token-errado"}, 401, "token errado"),
        ("/historico?limite=999999", {"X-Admin-Token": token}, 200, "token correto, limite abusivo"),
        ("/docs", {}, 404, "documentacao interativa"),
        ("/openapi.json", {}, 404, "esquema da API"),
        ("/api/historico", {}, 404, "rota interna pelo proxy"),
    ]
    tudo_ok = bool(token)
    for rota, cabecalhos, esperado, descricao in casos:
        status, corpo = http(rota, cabecalhos=cabecalhos)
        ok = status == esperado
        tudo_ok = tudo_ok and ok
        ev.linha(f"GET {rota:<26} ({descricao}): HTTP {status}, esperado {esperado} -> "
                 f"{'OK' if ok else 'FALHA'}")
        if "limite" in rota and status == 200:
            ev.linha(f"  itens devolvidos: {corpo.count(chr(34) + 'criado_em' + chr(34))} (maximo 50)")
    ev.linha("\nRotas da calculadora (rede interna):")
    for rota in ("/docs", "/openapi.json"):
        _, saida = ev.comando(["docker", "exec", API, "curl", "-s", "-o", "/dev/null", "-w",
                               "%{http_code}", f"http://localhost:8001{rota}"])
        tudo_ok = tudo_ok and saida.strip() == "404"
    registrar("rotas protegidas", tudo_ok)


if __name__ == "__main__":
    if not (AULA / ".env").exists():
        raise SystemExit("Falta Aula13/.env. Rode: python Aula13/gerar_env.py")
    for etapa in (auditar_historico, prova_de_fogo, checar_env, portas_e_redes,
                  camadas_das_imagens, permissoes_no_banco, anti_bola):
        etapa()
    ev = Evidencia("00_resumo_fase1.txt", "Resumo da Fase 1")
    for linha in resumo:
        ev.linha(linha)
