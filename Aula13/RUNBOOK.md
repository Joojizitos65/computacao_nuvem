# RUNBOOK: Mini Radar ENEM (v4)

Comandos executados na raiz do repositório. Documentos relacionados:
[SPOF.md](./SPOF.md) (pontos únicos de falha), [DADOS.md](./DADOS.md) (camadas de dados) e
[DESEMPENHO.md](./DESEMPENHO.md) (experimento de desempenho).

## Serviço

Aplicação web que recebe de 1 a 10 notas do ENEM e devolve a nota de corte calculada. Seis
containers em quatro redes; só o proxy publica porta no host.

| Container | Função | Porta | Redes | Limite (CPU / memória) |
|---|---|---|---|---|
| `radar-proxy` | Nginx, entrada única | `127.0.0.1:5000` no host (8080 no container) | public-net, frontend-net | 0,25 / 64 MiB |
| `radar-enem-web` | Flask + gunicorn | 5000 interna | frontend-net, app-net | 1,0 (`WEB_CPUS`) / 192 MiB |
| `radar-enem-calculadora` | FastAPI | 8001 interna | app-net, backend-net | 1,0 / 512 MiB |
| `radar-enem-postgres` | Dados | 5432 interna | backend-net | 0,5 / 256 MiB |
| `radar-enem-redis` | Cache | 6379 interna | backend-net | 0,25 / 96 MiB |
| `radar-enem-minio` | Arquivos | 9000 interna | backend-net | 0,5 / 384 MiB |

### Portas expostas

Somente **`127.0.0.1:5000`** (proxy). Banco, cache, arquivos, API e web não têm porta no host,
e as redes `frontend-net`, `app-net` e `backend-net` são `internal`. Na publicação, o HTTPS
(443) deve terminar na entrada pública.

## Pré-requisitos

- Docker com o plugin Compose (`docker compose version`), com permissão para o seu usuário
  (grupo `docker`).
- Python 3 (só para gerar o `.env` e rodar os scripts de evidência).
- Porta 5000 livre no host. Se a stack da Aula 08 estiver no ar, derrube-a: os nomes dos
  containers coincidem.
- Cerca de 1 GiB de memória livre para a stack (uso medido em repouso: ~330 MiB).

## Variáveis de ambiente

O arquivo `Aula13/.env` **não é versionado** (está no `.gitignore`). O modelo, só com nomes, é
[`.env.example`](./.env.example). Para criar um com senhas aleatórias:

```bash
python3 Aula13/gerar_env.py
```

| Variável | Para que serve | Sensível? | Padrão |
|---|---|---|---|
| `APP_VERSION` | Versão da imagem e da aplicação | Não | `v4` |
| `AMBIENTE` | `producao` desliga a documentação da API | Não | `producao` |
| `BIND_ADDR` | Endereço em que o proxy publica a porta 5000 | Não | `127.0.0.1` |
| `POSTGRES_USER`, `POSTGRES_DB` | Administrador e nome do banco | Não | `radar_admin`, `radar` |
| `POSTGRES_PASSWORD` | Senha do administrador do banco | **Sim** | obrigatória |
| `RADAR_BACKEND_PASSWORD` | Senha da conta de serviço da API | **Sim** | obrigatória |
| `REDIS_PASSWORD` | Senha do Redis | **Sim** | obrigatória |
| `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` | Credenciais do MinIO | **Sim** | obrigatórias |
| `HISTORICO_TOKEN` | Token da rota administrativa `/historico` | **Sim** | vazio (rota desligada) |
| `CACHE_ATIVO`, `CACHE_TTL` | Liga/desliga o cache e define a validade (s) | Não | `true`, `300` |
| `WEB_CPUS` | Limite de CPU do `web_app` | Não | `1.0` |

## Inicialização

```bash
docker compose -f Aula13/docker-compose.yml up -d --build   # subir (primeira vez ou após mudar código)
docker compose -f Aula13/docker-compose.yml up -d           # subir sem reconstruir (após reiniciar o PC)
docker compose -f Aula13/docker-compose.yml ps              # estado: todos devem ficar "healthy"
docker compose -f Aula13/docker-compose.yml down            # parar (NÃO use -v: apaga os dados)
```

Com `restart: unless-stopped`, os containers voltam sozinhos quando o Docker reinicia. Os dados
ficam nos volumes `radar13-pgdata`, `radar13-redisdata` e `radar13-miniodata`.

![Os seis containers em execução e saudáveis; só o proxy publica porta no host](prints/13_stack_saudavel.png)

*Os seis containers em execução e saudáveis; só o proxy publica porta no host*

## Health check, logs e monitoramento

```bash
curl -i http://127.0.0.1:5000/health                        # saúde pelo proxy: 200 = ok
docker logs --tail 50 radar-enem-web                        # logs do web (requisições e erros)
docker logs --tail 50 radar-enem-calculadora                # logs da API (armazenamento)
docker logs --tail 15 radar-proxy                           # logs do proxy
docker stats --no-stream                                    # CPU, memória e rede
```

| `/health` responde | Significado |
|---|---|
| 200 | Web e calculadora saudáveis |
| 503 (`dependencia_calculadora: indisponivel`) | A calculadora caiu |
| 502 ou 504 | O web está parado, pausado ou fora da `frontend-net` |

O health check do Docker roda dentro do container e **não** vê a rede (o web ficou `healthy`
durante o incidente de 504). O monitoramento deve chamar o `/health` **pelo proxy**.

Histórico (rota administrativa): `GET /historico` com o cabeçalho `X-Admin-Token` igual ao
`HISTORICO_TOKEN` do `.env`.

## Atualização e rollback

**Atualizar** (guarde um backup antes, veja a seção abaixo):

```bash
git pull
docker compose -f Aula13/docker-compose.yml up -d --build
curl -i http://127.0.0.1:5000/health
```

Para manter a versão anterior disponível, publique a nova com outro `APP_VERSION`; as imagens
`radar-enem-web:<versão>` e `radar-enem-calculadora:<versão>` ficam lado a lado:

```bash
APP_VERSION=v5 docker compose -f Aula13/docker-compose.yml up -d --build
```

**Rollback** (exige que a imagem antiga ainda exista: confira com `docker images | grep radar-enem`):

```bash
APP_VERSION=v4 docker compose -f Aula13/docker-compose.yml up -d --no-build
curl -i http://127.0.0.1:5000/health
```

Limites: o projeto não tem migrações de banco, então o rollback troca só o código. Não rode
`docker image prune -a` se quiser poder voltar. 

**Rotina testada em 06/12/2026:** atualização para `v5` (`/health` respondeu
`"versao":"v5"`) e rollback para `v4` com `--no-build` (`/health` respondeu `"versao":"v4"`).
Depois do rollback, `docker ps` mostrou web e calculadora de volta nas imagens `:v4`; proxy,
banco, cache e MinIO não foram recriados (seguiam no ar havia 9 minutos).

![Atualização para a versão v5: imagens construídas e /health com versao v5](prints/17_rollback_v5.png)

*Atualização para a versão v5: imagens construídas e `/health` com `versao: v5`*

![Rollback para a versão v4: /health com versao v4 e imagens :v4 em execução](prints/17_rollback_v4.png)

*Rollback para a versão v4: `/health` com `versao: v4` e imagens `:v4` em execução*

## Backup e recuperação

### O que é copiado

| Dado | Como é protegido | Por quê |
|---|---|---|
| PostgreSQL (`app.resultados`, `analytics.*`) | `pg_dump` em formato custom, diário | É a fonte da verdade do histórico |
| Arquivos do MinIO | Cópia do volume (opcional) | São exportações JSON dos mesmos registros do banco; podem ser regeneradas a partir dele |
| Redis | Não é copiado | É só cache e se recompõe sozinho |
| `.env` | Guardado **fora do repositório e fora do host** (gerenciador de senhas) | Sem ele não há como recriar o serviço; nunca vai ao Git |

### Fazer o backup

```bash
mkdir -p backups
docker exec radar-enem-postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > backups/radar-$(date +%Y%m%d-%H%M%S).dump
```

Conferir que o arquivo é legível (deve listar a tabela `resultados`):

```bash
docker exec -i radar-enem-postgres pg_restore -l < backups/radar-<data>.dump | grep resultados
```

Cópia opcional dos arquivos do MinIO:

```bash
docker run --rm -v radar13-miniodata:/dados:ro -v "$PWD/backups:/backup" alpine tar czf /backup/minio-$(date +%Y%m%d).tar.gz -C /dados .
```

**Rotina proposta:** diária, mantendo os 7 últimos e copiando para fora do host (o objetivo é
sobreviver à perda do disco):

```bash
ls -t backups/radar-*.dump | tail -n +8 | xargs -r rm
```

A pasta `backups/` está no `.gitignore` (contém dados).

### Restaurar

1. Pare a API, para ninguém gravar durante a restauração:

```bash
docker stop radar-enem-calculadora
```

2. Restaure o dump escolhido:

```bash
docker exec -i radar-enem-postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < backups/radar-<data>.dump
```

3. Religue a API e valide:

```bash
docker start radar-enem-calculadora
curl -i http://127.0.0.1:5000/health
```

Os privilégios da conta `radar_backend` voltam junto com o dump (só `SELECT` e `INSERT`).

### Teste automatizado (evidência)

```bash
python3 Aula13/scripts/fase5_backup.py
```

Faz o backup, **apaga o histórico local**, restaura e confere se a contagem de linhas voltou
ao valor original e se os privilégios continuam corretos. Saída em
`evidencias/16_backup_restore.txt`.

**Resultado medido (06/12/2026):** dump de 1620 linhas com 53.309 bytes; após apagar todas as
linhas, a restauração devolveu as 1620 (perda até restauração em 0,5 s) e a conta
`radar_backend` manteve `SELECT` e `INSERT` e continuou sem `DELETE` e `UPDATE`. A API voltou
a responder `200` em 4,1 s. O volume é pequeno, então o tempo não se estende a bases grandes.

![Backup, perda simulada e restauração do PostgreSQL](prints/16_backup_restore.png)

*Backup, perda simulada e restauração do PostgreSQL*

### Se o host ou o volume forem perdidos

1. Instale Docker e clone o repositório na máquina nova.
2. Recoloque o `.env` guardado (ou gere um novo com `gerar_env.py` e, nesse caso, as senhas do
   dump antigo não importam: as contas são recriadas pelo `db/01-init.sh`).
3. `docker compose -f Aula13/docker-compose.yml up -d --build`.
4. Restaure o último dump (passos acima) e valide o `/health`.

Tempo estimado: 20 a 30 minutos.

## Alerta operacional: aplicação indisponível

| Campo | Definição |
|---|---|
| Métrica | Status HTTP de `GET /health` pelo proxy |
| Limiar e janela | Diferente de 200 em 3 verificações seguidas, a cada 30 s (cerca de 90 s) |
| Impacto no usuário | Não consegue calcular a nota |
| Resposta imediata | Seguir "O que fazer quando cair" |

Proposta de monitor externo gratuito: ver M1 em [SPOF.md](./SPOF.md).

## O que fazer quando cair

**Colete as evidências antes de reiniciar.**

```bash
curl -i http://127.0.0.1:5000/health
docker ps -a
docker logs --tail 30 radar-enem-web
docker logs --tail 15 radar-proxy
docker inspect --format '{{.State.Status}} | OOM={{.State.OOMKilled}} | Exit={{.State.ExitCode}}' radar-enem-web
docker inspect --format '{{range $n, $_ := .NetworkSettings.Networks}}{{$n}} {{end}}' radar-enem-web
```

| Diagnóstico | Correção |
|---|---|
| Web fora da `frontend-net` (502 ou 504; observado 504) | `docker network connect --alias web_app radar-enem_frontend-net radar-enem-web` |
| Web pausado (504) | `docker unpause radar-enem-web` |
| Web parado (502) | `docker start radar-enem-web` |
| `OOM=true` | Revisar `mem_limit` no compose e recriar o serviço |
| `/health` 503 com `dependencia_calculadora: indisponivel` | `docker logs radar-enem-calculadora`, depois `docker start radar-enem-calculadora` |
| Banco parado | `docker start radar-enem-postgres`, espere ficar `healthy` e reinicie a API: `docker restart radar-enem-calculadora`. Com o banco parado a API continua calculando, sem gravar o histórico |
| Dados perdidos ou corrompidos | Seção "Backup e recuperação" |

O `--alias web_app` é obrigatório ao reconectar: sem ele o proxy não resolve o nome do serviço.

Valide com `curl -i http://127.0.0.1:5000/health` (esperado: 200) e registre o horário.
