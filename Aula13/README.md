# Aula 13: Operação Blindagem & War Room (Radar ENEM)

Segurança, rede, IAM, observabilidade, caos e FinOps sobre o Mini Radar ENEM.
Itens 1 a 7 do Checklist Unificado. O texto da entrega está em [RELATORIO.md](./RELATORIO.md);
a operação do serviço, em [RUNBOOK.md](./RUNBOOK.md).

## Como executar (PC com Docker)

Pré-requisitos: Git, Docker em execução, Python 3 e a porta 5000 livre.
No Linux/macOS use `python3` no lugar de `python`.

### 0. Preparação

```bash
git clone https://github.com/Joojizitos65/computacao_nuvem.git
cd computacao_nuvem
git switch aula13-war-room

# Se a stack da Aula 08 estiver no ar, derrube (os nomes dos containers são os mesmos)
docker compose -f Aula08/docker-compose.yml down

python Aula13/gerar_env.py
docker compose -f Aula13/docker-compose.yml up -d --build
docker compose -f Aula13/docker-compose.yml ps      # espere todos ficarem "healthy"
```

### 1. Fase 1 (itens 1 a 4)

Antes, rode `git status`: não pode haver arquivo preparado para commit.

```bash
python Aula13/scripts/fase1.py
```

Faz a varredura do histórico, o teste do pre-commit, a checagem do `.env`, o teste de
portas, a auditoria das imagens, o teste de permissões no banco e o anti-BOLA.
O resumo aparece no fim e fica em `evidencias/00_resumo_fase1.txt`.
O script ativa o hook (`git config core.hooksPath .githooks`).

### 2. Carga (item 5)

```bash
python Aula13/scripts/fase2_carga.py
```

### 3. Caos (itens 5 e 6)

Um integrante injeta a falha e outro, sem ver o comando, faz o plantão.

```bash
python Aula13/scripts/caos.py injetar               # sabotador
python Aula13/scripts/caos.py investigar            # plantonista (o MTTR começa aqui)
python Aula13/scripts/caos.py recuperar rede        # ou: despausar | iniciar
```

Escolha a ação **pelas evidências**:

| Sinal observado | Hipótese |
|---|---|
| Container `Up`, mas sem a `frontend-net` na lista de redes | rede |
| Status `Up ... (Paused)` | despausar |
| Status `Exited` | iniciar |

### 4. Prints para o PDF

| Print | Comando que mostra |
|---|---|
| Varredura do gitleaks | `fase1.py` (trecho 01) |
| Commit bloqueado | `fase1.py` (trecho 02) |
| Portas `BLOQUEADO` e redes `Internal=true` | `fase1.py` (trecho 04) |
| Permissões negadas no banco | `fase1.py` (trecho 06) |
| Rotas protegidas | `fase1.py` (trecho 07) |
| Resultado da carga e `docker stats` | `fase2_carga.py` |
| Logs de sucesso e erro | `fase2_carga.py` (trecho 11) |
| Investigação e MTTR | `caos.py` |

### 5. Enviar as evidências

Revise os arquivos de `Aula13/evidencias/` antes do commit. Cada integrante deve fazer
o próprio commit, com o próprio usuário Git.

```bash
git add Aula13/evidencias
git commit -m "Aula13: evidencias da execucao"
git push
```

## Problemas comuns

| Sintoma | O que fazer |
|---|---|
| `defina no .env` ao subir | Rode `python Aula13/gerar_env.py` |
| API não conecta no banco depois de recriar o `.env` | O volume guarda a senha antiga: `docker compose -f Aula13/docker-compose.yml down -v` e suba de novo |
| Porta 5432 aparece `ABERTO` | Verifique se há um PostgreSQL instalado no próprio PC. `docker ps` mostra se algum container publica a porta |
| Commit bloqueado com "nem gitleaks nem docker" | O hook bloqueia por segurança. Abra o Docker, ou instale o gitleaks |
| `minio` não fica `healthy` | `docker logs radar-enem-minio` |

Parar tudo: `docker compose -f Aula13/docker-compose.yml down` (acrescente `-v` para apagar os dados).
