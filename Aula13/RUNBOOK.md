# RUNBOOK: Mini Radar ENEM (v4)

Comandos executados na raiz do repositório.

## Serviço

| Container | Função | Porta | Redes |
|---|---|---|---|
| `radar-proxy` | Nginx, entrada única | `127.0.0.1:5000` no host | public-net, frontend-net |
| `radar-enem-web` | Flask + gunicorn | 5000 interna | frontend-net, app-net |
| `radar-enem-calculadora` | FastAPI | 8001 interna | app-net, backend-net |
| `radar-enem-postgres` | Dados | 5432 interna | backend-net |
| `radar-enem-redis` | Cache | 6379 interna | backend-net |
| `radar-enem-minio` | Arquivos | 9000 interna | backend-net |

Variáveis: ver [.env.example](./.env.example). Gerar com `python Aula13/gerar_env.py`.

## Operação

```bash
docker compose -f Aula13/docker-compose.yml up -d --build   # subir
docker compose -f Aula13/docker-compose.yml ps              # estado
curl -i http://127.0.0.1:5000/health                        # saúde
docker logs --tail 50 radar-enem-web                        # logs
docker stats --no-stream                                    # recursos
```

Histórico (rota administrativa): `GET /historico` com o cabeçalho `X-Admin-Token`
igual ao `HISTORICO_TOKEN` do `.env`.

## Alerta operacional: aplicação indisponível

| Campo | Definição |
|---|---|
| Métrica | Status HTTP de `GET /health` pelo proxy |
| Limiar e janela | Diferente de 200 em 3 verificações seguidas, a cada 30 s (cerca de 90 s) |
| Impacto no usuário | Não consegue calcular a nota |
| Resposta imediata | Seguir "O que fazer quando cair" |

O alerta está especificado, mas ainda não está automatizado.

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

O `--alias web_app` é obrigatório ao reconectar: sem ele o proxy não resolve o nome do serviço.

Valide com `curl -i http://127.0.0.1:5000/health` (esperado: 200) e registre o horário.
