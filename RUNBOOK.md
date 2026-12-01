# RUNBOOK: Radar ENEM em produção (v5)

Guia para operar o serviço. Comandos executados na raiz do repositório, com Docker em
execução. No Linux use `python3`.

## 1. Descrição

Aplicação Streamlit que compara a nota de um candidato com os microdados do Enem 2023,
usando o nível socioeconômico (INSE).

| Container | Função | Porta | Redes |
|---|---|---|---|
| `radar-prod-proxy` | Nginx, entrada única | `8080` no host (configurável) | public-net, app-net |
| `radar-prod-app` | Streamlit | 8501, somente interna | app-net (interna) |

Dados: volume `radar-prod-dados`, montado somente leitura em `/app/dados`.

## 2. Pré-requisitos

- Docker com Compose, Git e Python 3.
- Servidor com pelo menos 2 GB de RAM.
- Para gerar os dados do zero: cerca de 3 GB livres, 12 GB de RAM e acesso ao site do INEP.

## 3. Variáveis de ambiente

Não há senhas nem chaves nesta stack.

| Variável | Padrão | Função |
|---|---|---|
| `APP_VERSION` | `v5` | Tag da imagem do app (usada no rollback) |
| `BIND_ADDR` | `127.0.0.1` | Endereço publicado. Em servidor público: `0.0.0.0` |
| `PORTA_PUBLICA` | `8080` | Porta publicada pelo proxy |
| `RADAR_ANALISES_PARALELAS` | `2` | Cálculos simultâneos; os demais aguardam |
| `RADAR_ANALYTICS` | `1` | `0` volta ao cálculo original (exige os microdados; só para comparação) |

## 4. Dados

```bash
python producao/dados.py preparar     # só na máquina de preparo: INEP -> raw -> processed -> analytics
python producao/dados.py empacotar    # gera producao/pacote/radar-dados-2023.tar.gz e o .sha256
python producao/dados.py carregar     # restaura o pacote no volume radar-prod-dados
```

## 5. Inicialização

```bash
python producao/dados.py carregar                                   # primeira vez (cria o volume)
docker compose -f producao/docker-compose.yml up -d --build --wait
docker compose -f producao/docker-compose.yml ps                    # os dois "healthy"
```

### Publicar em um servidor novo

Roteiro ainda **não testado em servidor na nuvem**.

```bash
git clone -b entrega-final https://github.com/Joojizitos65/computacao_nuvem.git
cd computacao_nuvem
# copiar radar-dados-2023.tar.gz e .sha256 para producao/pacote/ (ex.: scp)
python3 producao/dados.py carregar
BIND_ADDR=0.0.0.0 PORTA_PUBLICA=80 docker compose -f producao/docker-compose.yml up -d --build --wait
```

No firewall do provedor: liberar 80/443 para todos e 22 somente para o IP de administração.

## 6. Health check

```bash
curl -i http://127.0.0.1:8080/health          # 200 "ok": proxy e aplicação respondendo
```

O health check do Docker roda dentro do container e **não detecta queda de rede**. Monitore
sempre pelo proxy.

## 7. Logs

```bash
docker logs --tail 50 radar-prod-proxy        # requisições e erros de conexão
docker logs --tail 50 radar-prod-app          # "analise ok", "analise recusada", "analise falhou"
docker logs -f radar-prod-app
```

Rotação: 3 arquivos de 10 MB por container. Os logs guardam UF, área e duração, sem nota,
idade ou outro dado do candidato.

## 8. Monitoramento e alertas

```bash
docker stats --no-stream radar-prod-proxy radar-prod-app
```

| Alerta | Limiar e janela | Impacto | Ação |
|---|---|---|---|
| Aplicação indisponível | `/health` diferente de 200 em 3 verificações a cada 30 s | Ninguém usa o serviço | Seção 11 |
| Memória do app | Acima de 85% de 1280 MiB por 5 min | Risco de o container ser encerrado | Reduzir `RADAR_ANALISES_PARALELAS` ou aumentar a instância |

Os alertas estão especificados, mas ainda não automatizados.

## 9. Portas

| Porta | Quem escuta | Exposição |
|---|---|---|
| 8080 (80 no servidor) | proxy | Pública |
| 8501 | app | Somente rede interna |
| 22 | SSH do servidor | Somente IP de administração |

## 10. Atualização e rollback

```bash
git pull
APP_VERSION=v6 docker compose -f producao/docker-compose.yml up -d --build --wait   # atualizar
curl -i http://127.0.0.1:8080/health
APP_VERSION=v5 docker compose -f producao/docker-compose.yml up -d --no-build --wait # voltar
```

Cada versão usa uma tag nova; a anterior permanece no servidor. Rollback medido: 8 s até
ficar saudável (`producao/evidencias/41_rollback.txt`).

## 11. O que fazer quando cair

**Colete as evidências antes de reiniciar.**

```bash
curl -i http://127.0.0.1:8080/health
docker ps -a
docker logs --tail 30 radar-prod-app
docker logs --tail 15 radar-prod-proxy
docker inspect --format '{{.State.Status}} | OOM={{.State.OOMKilled}} | Exit={{.State.ExitCode}}' radar-prod-app
docker inspect --format '{{range $n, $_ := .NetworkSettings.Networks}}{{$n}} {{end}}' radar-prod-app
```

| Sinal | Causa | Correção |
|---|---|---|
| 502/504 e app sem a `app-net` | Rede desconectada | `docker network connect --alias app radar-prod_app-net radar-prod-app` |
| 504 e status `Paused` | Container pausado | `docker unpause radar-prod-app` |
| 502 e status `Exited` | Aplicação parada | `docker start radar-prod-app` |
| `OOM=true` | Falta de memória | Reduzir `RADAR_ANALISES_PARALELAS`, aumentar `mem_limit` ou a instância |
| Tela com erro de dados ausentes | Volume vazio ou corrompido | Seção 12 |
| Falha após atualização | Versão com defeito | Rollback (seção 10) |
| Servidor perdido | Instância ou disco | Publicar em servidor novo (seção 5) |

Valide com HTTP 200 no `/health` e registre horário, causa e tempo de recuperação.

## 12. Backup e recuperação

| O quê | Como é preservado |
|---|---|
| Código e configuração | Repositório Git |
| Dados que o app usa | Pacote `radar-dados-2023.tar.gz` (cerca de 40 MB) com SHA-256 |
| Dados brutos | Baixados novamente do INEP (`preparar`) |
| Dados de usuários | Não há: nada é gravado |

- **Quando fazer:** a cada nova geração da camada `analytics` (`empacotar`).
- **Onde guardar:** fora do servidor (armazenamento de objetos ou segundo computador),
  mantendo os 3 últimos.
- **Restaurar:** `python producao/dados.py carregar` e depois
  `docker compose -f producao/docker-compose.yml restart app`.
- **Testado:** restauração em volume separado em 3 s, com resultados iguais aos da produção
  (`producao/evidencias/40_backup_restauracao.txt`).

## 13. Parada e limpeza

```bash
docker compose -f producao/docker-compose.yml down          # mantém o volume de dados
docker ps -a ; docker volume ls ; docker system df          # revisar antes de apagar qualquer coisa
```
