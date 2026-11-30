"""Desafio 2.2 - Engenharia do caos, com medicao de MTTR.

  python Aula13/scripts/caos.py injetar            (sabotador: injeta 1 falha sem revelar)
  python Aula13/scripts/caos.py investigar         (plantonista: coleta evidencias; inicia o MTTR)
  python Aula13/scripts/caos.py recuperar rede|despausar|iniciar
"""
import base64
import json
import random
import sys
import time

from comum import AULA, PROXY, REDE_FRONT, WEB, Evidencia, http, rodar

ESTADO = AULA / ".caos_estado.json"
FALHAS = {
    "A": ("Queda de rede: web_app desconectado da frontend-net",
          ["docker", "network", "disconnect", REDE_FRONT, WEB]),
    "B": ("Congelamento: container do web_app pausado", ["docker", "pause", WEB]),
    "C": ("Parada: container do web_app interrompido", ["docker", "stop", WEB]),
}
ACOES = {
    # --alias e obrigatorio: sem ele o proxy deixa de resolver o nome web_app
    "rede": ["docker", "network", "connect", "--alias", "web_app", REDE_FRONT, WEB],
    "despausar": ["docker", "unpause", WEB],
    "iniciar": ["docker", "start", WEB],
}


def ler():
    if not ESTADO.exists():
        sys.exit("Nenhuma falha ativa. Rode primeiro: caos.py injetar")
    return json.loads(ESTADO.read_text())


def injetar():
    if ESTADO.exists():
        sys.exit("Ja existe uma falha ativa. Investigue e recupere antes.")
    status, _ = http("/health")
    if status != 200:
        sys.exit(f"A aplicacao precisa estar saudavel antes do exercicio (HTTP {status}).")
    letra = random.choice(list(FALHAS))
    codigo, saida = rodar(FALHAS[letra][1])
    if codigo:
        sys.exit(f"Nao foi possivel injetar a falha:\n{saida}")
    ESTADO.write_text(json.dumps({"f": base64.b64encode(letra.encode()).decode(),
                                  "injetado": time.time()}))
    print("Falha injetada. Chame o plantonista.")


def investigar():
    estado = ler()
    primeira = "detectado" not in estado
    estado.setdefault("detectado", time.time())
    ESTADO.write_text(json.dumps(estado))
    ev = Evidencia("12_incidente.txt", "Incidente: deteccao e investigacao", anexar=not primeira)
    status, corpo = http("/health")
    ev.linha(f"\nGET /health -> HTTP {status}\n{corpo[:600]}")
    ev.comando(["docker", "ps", "-a", "--filter", "name=radar",
                "--format", "table {{.Names}}\t{{.Status}}\t{{.Ports}}"])
    ev.comando(["docker", "logs", "--tail", "30", WEB])
    ev.comando(["docker", "logs", "--tail", "15", PROXY])
    ev.comando(["docker", "inspect", "--format",
                "{{.State.Status}} | OOM={{.State.OOMKilled}} | Exit={{.State.ExitCode}}", WEB])
    ev.comando(["docker", "inspect", "--format",
                "redes: {{range $nome, $_ := .NetworkSettings.Networks}}{{$nome}} {{end}}", WEB])
    ev.linha("\nAnalise as saidas e escolha: caos.py recuperar rede|despausar|iniciar")


def recuperar(acao):
    estado = ler()
    if "detectado" not in estado:
        sys.exit("Regra de ouro: rode 'caos.py investigar' antes de recuperar.")
    ev = Evidencia("12_incidente.txt", f"Incidente: recuperacao ({acao})", anexar=True)
    ev.comando(ACOES[acao])
    limite = time.time() + 60
    while time.time() < limite:
        status, corpo = http("/health")
        if status == 200:
            agora = time.time()
            ev.linha(f"\nGET /health -> HTTP 200\n{corpo}")
            ev.linha(f"MTTR (deteccao ate recuperacao): {agora - estado['detectado']:.0f} s")
            ev.linha(f"Indisponibilidade total (injecao ate recuperacao): {agora - estado['injetado']:.0f} s")
            letra = base64.b64decode(estado["f"]).decode()
            ev.linha(f"Falha que havia sido injetada: {letra} - {FALHAS[letra][0]}")
            ESTADO.unlink()
            return
        time.sleep(2)
    ev.linha(f"\nO /health continua sem responder 200 (ultimo: HTTP {status}). "
             "Revise o diagnostico e tente outra acao.")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["injetar"]:
        injetar()
    elif args == ["investigar"]:
        investigar()
    elif len(args) == 2 and args[0] == "recuperar" and args[1] in ACOES:
        recuperar(args[1])
    else:
        sys.exit(__doc__)
