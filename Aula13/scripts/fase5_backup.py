"""Item 17: prova que o backup do PostgreSQL funciona, restaurando depois de uma perda.

Fluxo (a API fica parada durante o teste, para o banco nao mudar):
  1. gera alguns registros pela rota /exibir_nota (se houver menos de 3)
  2. para a calculadora_api e conta as linhas de app.resultados
  3. faz o dump (pg_dump -Fc) em backups/ e confere que o arquivo e legivel
  4. SIMULA A PERDA: apaga todas as linhas de app.resultados
  5. restaura (pg_restore --clean) e confere se a contagem voltou ao valor original
  6. confere os privilegios da conta radar_backend e religa a API

ATENCAO: o passo 4 apaga o historico de calculos do ambiente local. O dump do passo 3 e
conferido antes, e o arquivo fica em backups/ (fora do Git) caso o restore precise ser manual.

Pre-requisito: stack no ar. Uso:  python3 Aula13/scripts/fase5_backup.py
Saida: Aula13/evidencias/16_backup_restore.txt
"""
import datetime
import json
import random
import subprocess
import sys
import time
import urllib.error
import urllib.request

from comum import API, BANCO, BASE_URL, RAIZ, Evidencia, http, rodar

BACKUPS = RAIZ / "backups"
PSQL = 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "{}"'


def sql(consulta):
    codigo, saida = rodar(["docker", "exec", BANCO, "sh", "-c", PSQL.format(consulta)])
    return codigo, saida.strip()


def contar():
    codigo, saida = sql("SELECT count(*) FROM app.resultados")
    if codigo != 0 or not saida.isdigit():
        sys.exit(f"Nao consegui contar as linhas: {saida}")
    return int(saida)


def gerar_registro():
    notas = [round(random.uniform(300, 900), 1) for _ in range(5)]  # inedito: nao cai no cache
    req = urllib.request.Request(BASE_URL + "/exibir_nota", data=json.dumps({"notas": notas}).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def aguardar_saude(limite=90):
    inicio = time.time()
    while time.time() - inicio < limite:
        if http("/health")[0] == 200:
            return round(time.time() - inicio, 1)
        time.sleep(2)
    return None


def main():
    if http("/health")[0] != 200:
        sys.exit("Stack fora do ar: suba o compose antes (veja o cabecalho do script).")

    ev = Evidencia("16_backup_restore.txt", "Backup e restauracao do PostgreSQL (item 17)")

    ev.linha("\n## 1. Dados de teste")
    while contar() < 3:
        ev.linha(f"POST /exibir_nota -> HTTP {gerar_registro()}")
    ev.linha(f"Linhas em app.resultados: {contar()}")

    ev.linha("\n## 2. Congelando a escrita (calculadora_api parada)")
    ev.comando(["docker", "stop", API])
    antes = contar()
    ev.linha(f"Linhas antes do backup: {antes}")

    ev.linha("\n## 3. Backup")
    BACKUPS.mkdir(exist_ok=True)
    arquivo = BACKUPS / f"radar-{datetime.datetime.now():%Y%m%d-%H%M%S}.dump"
    try:
        with arquivo.open("wb") as destino:
            p = subprocess.run(["docker", "exec", BANCO, "sh", "-c",
                                'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc'],
                               cwd=RAIZ, stdout=destino, stderr=subprocess.PIPE)
        ev.linha(f"pg_dump -> codigo {p.returncode}; arquivo {arquivo.name}; {arquivo.stat().st_size} bytes")
        with arquivo.open("rb") as origem:
            lista = subprocess.run(["docker", "exec", "-i", BANCO, "pg_restore", "-l"],
                                   cwd=RAIZ, stdin=origem, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        legivel = lista.returncode == 0 and "resultados" in lista.stdout
        ev.linha(f"Dump legivel (pg_restore -l lista a tabela resultados): {'SIM' if legivel else 'NAO'}")
        if p.returncode != 0 or arquivo.stat().st_size == 0 or not legivel:
            sys.exit("Backup invalido: nada foi apagado.")

        ev.linha("\n## 4. Simulando a perda de dados")
        t0 = time.perf_counter()
        sql("DELETE FROM app.resultados")
        ev.linha(f"Linhas depois do DELETE: {contar()}")

        ev.linha("\n## 5. Restauracao")
        with arquivo.open("rb") as origem:
            r = subprocess.run(["docker", "exec", "-i", BANCO, "sh", "-c",
                                'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner'],
                               cwd=RAIZ, stdin=origem, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True)
        ev.linha(f"pg_restore -> codigo {r.returncode}")
        if r.stderr.strip():
            ev.linha("Mensagens do pg_restore:\n" + r.stderr.strip()[:800])
        depois = contar()
        ev.linha(f"Linhas depois da restauracao: {depois}")
        ev.linha(f"RESULTADO: {'OK, contagem recuperada' if depois == antes else 'FALHOU, contagem diferente'} "
                 f"({antes} antes do backup, {depois} depois do restore)")
        ev.linha(f"Tempo da perda ate a restauracao: {time.perf_counter() - t0:.1f} s")

        ev.linha("\n## 6. Privilegios da conta radar_backend apos o restore")
        for acao, esperado in (("INSERT", "t"), ("SELECT", "t"), ("DELETE", "f"), ("UPDATE", "f")):
            _, valor = sql(f"SELECT has_table_privilege('radar_backend','app.resultados','{acao}')")
            ev.linha(f"{acao:7} -> {valor} (esperado {esperado}) {'OK' if valor == esperado else 'DIVERGE'}")
    finally:
        ev.linha("\n## 7. Religando a API")
        ev.comando(["docker", "start", API])
        tempo = aguardar_saude()
        ev.linha(f"/health voltou a 200 em {tempo} s" if tempo is not None
                 else "ATENCAO: /health nao voltou a 200 em 90 s")
        ev.linha(f"Dump guardado em {arquivo}")


if __name__ == "__main__":
    main()
