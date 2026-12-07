# Radar ENEM: Entrega Final de Infraestrutura em Nuvem

**Unidade curricular:** Computação em Nuvem (4ª fase CDIA), SENAI/SC<br>
**Repositório:** https://github.com/Joojizitos65/computacao_nuvem (pasta `Aula13/`)<br>
**URL pública:** https://radar-enem-onfz.onrender.com<br>
**Health check:** https://radar-enem-onfz.onrender.com/health

## Equipe e contribuição individual

| Integrante | Camada sob responsabilidade | Commits |
|---|---|---|
| João Vitor Lucas Schmidt | Operação e deploy | [preencher com os hashes] |
| Lucas Jahn | Backend | [preencher com os hashes] |
| Filipe | Dados | [preencher com os hashes] |
| Bernardo | Observabilidade e custos | [preencher com os hashes] |

## Sumário dos 18 itens

| Bloco | Itens | Seção |
|---|---|---|
| 1. Segurança, redes e observabilidade | 1 a 7 | Parte 1 |
| 2. Disponibilidade, desempenho e otimização | 8 a 12 | Parte 2 |
| 3. Base arquitetural, persistência e produção | 13 a 18 | Parte 3 |

Documentos completos no repositório: `RELATORIO.md`, `SPOF.md`, `DESEMPENHO.md`, `DADOS.md`,
`DEPLOY.md` e `RUNBOOK.md`, todos em `Aula13/`.

---

# Parte 1: Segurança, redes e observabilidade

## Item 1. Segregação de rede e portas mínimas

```mermaid
flowchart LR
    U["Usuário"] -->|"HTTP :5000"| P
    subgraph PUB["public-net"]
        P["radar-proxy (Nginx)"]
    end
    P -->|"frontend-net (interna) :5000"| W["web_app"]
    W -->|"app-net (interna) :8001"| A["calculadora_api"]
    subgraph BACK["backend-net (interna)"]
        DB[("PostgreSQL :5432")]
        R[("Redis :6379")]
        M[("MinIO :9000")]
    end
    A --> DB
    A --> R
    A --> M
```

| Porta | Serviço | Publicada no host? | Justificativa |
|---|---|---|---|
| 5000 | radar-proxy | Sim, em `127.0.0.1` | Único ponto de entrada |
| 5000 | web_app | Não | Só o proxy acessa |
| 8001 | calculadora_api | Não | Só o web_app acessa |
| 5432 / 6379 / 9000 | PostgreSQL / Redis / MinIO | Não | Só a API acessa |
| 9001 / 22 | Console MinIO / SSH | Não existe | Console desligado; sem SSH |

![Containers em execução: somente o proxy publica porta no host](prints/01_containers_e_portas.png)

*Containers em execução: somente o proxy publica porta no host*

Na versão publicada no Render, a única entrada é o HTTPS da borda do Render; a API escuta em
`127.0.0.1:8001` dentro do container, e o banco e o cache são acessados por URL interna.

## Item 2. Isolamento de dados e banco

As redes `frontend-net`, `app-net` e `backend-net` são `internal`; o teste de portas, feito a
partir do host, confirma que banco, cache, arquivos e API não são acessíveis:

```text
radar-enem_public-net   | Internal=false | radar-proxy
radar-enem_frontend-net | Internal=true  | radar-proxy radar-enem-web
radar-enem_app-net      | Internal=true  | radar-enem-web radar-enem-calculadora
radar-enem_backend-net  | Internal=true  | radar-enem-postgres radar-enem-redis radar-enem-minio radar-enem-calculadora

  5432  PostgreSQL      BLOQUEADO (OK)
  6379  Redis           BLOQUEADO (OK)
  9000  MinIO API       BLOQUEADO (OK)
  9001  MinIO console   BLOQUEADO (OK)
  8001  Calculadora     BLOQUEADO (OK)
  5000  Proxy web       ABERTO (esperado)
```

![Redes internas e teste negativo de portas](prints/02_redes_e_portas_bloqueadas.png)

*Redes internas e teste negativo de portas*

Proxy, web e API também rodam com sistema de arquivos somente leitura, `cap_drop: ALL`,
`no-new-privileges` e limites de CPU e memória.

## Item 3. Zero credenciais no repositório

| Controle | Implementação | Resultado |
|---|---|---|
| Varredura do histórico | `gitleaks detect --log-opts=--all` | `no leaks found` (após triagem de falsos positivos) |
| Barreira antes do commit | `.githooks/pre-commit` com `gitleaks protect --staged` | `leaks found: 1`, commit bloqueado |
| `.env` fora do Git | `git check-ignore -v Aula13/.env` | `.gitignore:2:.env` |
| Modelo de variáveis | `.env.example` apenas com nomes | Versionado |
| Segredos no deploy | Variáveis de ambiente no painel do Render | Nada no repositório |

![Varredura do histórico sem achados, após a triagem](prints/03_gitleaks_sem_achados.png)

*Varredura do histórico sem achados, após a triagem*

![Commit com chave fictícia bloqueado pelo pre-commit](prints/04_commit_bloqueado.png)

*Commit com chave fictícia bloqueado pelo pre-commit*

![Arquivo .env ignorado pelo Git](prints/05_env_protegido.png)

*Arquivo .env ignorado pelo Git*

Pendência registrada no plano de correção (P1): valores de senha de laboratório continuam no
histórico antigo do repositório.

## Item 4. IAM e matriz de permissões

| Identidade / papel | Responsável | Recursos autorizados | Acesso mínimo | Negado explicitamente | Justificativa |
|---|---|---|---|---|---|
| Admin / Ops | João Vitor | Provedor, segredos, deploy | Gerenciar deploy e variáveis | Alterar ou apagar dados brutos do ENEM | Quem publica não precisa mexer nos dados |
| Dev Backend | Lucas Jahn | Repositório e logs | Push em branch, leitura de logs | Banco de produção e segredos | Código e diagnóstico não exigem dados nem senhas |
| Eng. de Dados | Filipe | Camadas `raw` e `processed` | Leitura e escrita de datasets | Firewall, políticas IAM, billing | Trabalha só nos dados |
| SRE / FinOps (leitura) | Bernardo | Métricas, logs, painel de custos | Somente leitura e alertas | Deploy, segredos, escrita em dados | Observar não exige alterar |
| App Service Account `radar_backend` | Serviço | Schemas `analytics` e `app` | `SELECT` em `analytics`; `SELECT` e `INSERT` em `app.resultados` | `UPDATE`, `DELETE`, `DROP`, DDL e escrita em disco do container | O `INSERT` é a única escrita: grava o histórico de cálculos |

A conta de serviço está implementada em `db/01-init.sh` e foi testada:

```text
SELECT em analytics.estatisticas_area   PERMITIDO
SELECT em app.resultados                PERMITIDO
DELETE FROM app.resultados              ERROR: permission denied for table resultados
UPDATE app.resultados                   ERROR: permission denied for table resultados
DROP TABLE app.resultados               ERROR: must be owner of table resultados
CREATE TABLE app.invasao                ERROR: permission denied for schema app
touch /app/teste_escrita (container)    Read-only file system
```

![Conta radar_backend: leitura permitida, alteração e exclusão negadas](prints/06_permissoes_no_banco.png)

*Conta radar_backend: leitura permitida, alteração e exclusão negadas*

![Auditoria das rotas: /historico exige token, documentação da API desligada](prints/07_rotas_protegidas.png)

*Auditoria das rotas: `/historico` exige token, documentação da API desligada*

**Plano de correção das pendências da auditoria:**

| ID | Pendência ou achado | Ação | Situação |
|---|---|---|---|
| P1 | Senhas de laboratório no histórico Git | Reescrever o histórico com `git filter-repo` | Pendente |
| P2 | API usa o usuário administrador do MinIO | Criar usuário restrito ao bucket | Pendente |
| P3 | Sem HTTPS no ambiente local | Terminar TLS na entrada pública | Resolvido no Render (HTTPS automático) |
| P4 | `/historico` sem autenticação (BOLA) | Token administrativo e limite de 50 | Corrigido e verificado |
| P5 | Senhas padrão nos arquivos compose | Variáveis obrigatórias e `.env.example` | Corrigido |
| P6 | Rede única e MinIO publicado no host | Quatro redes e só o proxy publicado | Corrigido e verificado |

## Item 5. Logs, métricas e registro de falha

Repouso × rajada de 200 requisições com 10 threads:

| Métrica | Repouso | Durante a rajada (pico) | Diagnóstico técnico |
|---|---|---|---|
| CPU web_app | 0,02% | 50,85% | Chegou ao limite de 0,5 CPU: provável gargalo |
| CPU proxy / calculadora / banco | 0,00 / 0,39 / 0,00% | 15,82 / 15,68 / 7,15% | Folga; banco quase ocioso por causa do cache |
| Memória web_app | 67,19 / 192 MiB | 71,15 / 192 MiB | Estável |
| Latência média / p95 | n/a | 46,1 ms / 99,7 ms | Máxima de 114,2 ms |
| HTTP 2xx / 4xx / 5xx | n/a | 101 / 99 / 0 | Os 4xx são os provocados (401, 404, 422) |

![Resultado da rajada de 200 requisições](prints/08_resultado_carga.png)

*Resultado da rajada de 200 requisições*

![Consumo em repouso e durante a rajada](prints/09_repouso_x_carga.png)

*Consumo em repouso e durante a rajada*

**Logs de sucesso e de erro:**

```text
"POST /exibir_nota HTTP/1.0" 200 93
"GET /health HTTP/1.0" 200 103
WARNING [web_app] POST /exibir_nota -> 422: Informe de 1 a 10 notas entre 0 e 1000.
WARNING [web_app] GET /historico -> 401: Nao autorizado.
"GET /rota-inexistente-404 HTTP/1.0" 404 207
```

![Logs reais de requisições com sucesso e com erro](prints/10_logs_sucesso_e_erro.png)

*Logs reais de requisições com sucesso e com erro*

**Incidente injetado e recuperado:**

| Campo | Registro |
|---|---|
| Detecção | `GET /health` respondeu **HTTP 504** com todos os containers `healthy` |
| Causa raiz | `web_app` desconectado da `frontend-net` |
| Recuperação | `docker network connect --alias web_app radar-enem_frontend-net radar-enem-web` |
| Validação | `GET /health` HTTP 200 |
| MTTR | **11 s** |

![Detecção do incidente: HTTP 504 com todos os containers em execução](prints/11_incidente_deteccao.png)

*Detecção do incidente: HTTP 504 com todos os containers em execução*

![Health check respondendo HTTP 200 após a recuperação](prints/12_health_200.png)

*Health check respondendo HTTP 200 após a recuperação*

## Item 6. Alerta operacional

| Campo | Definição |
|---|---|
| Métrica monitorada | Status HTTP de `GET /health` pelo proxy |
| Limiar e janela | Diferente de 200 (ou sem resposta em 5 s) em 3 verificações seguidas, a cada 30 s (cerca de 90 s) |
| Impacto esperado | O usuário não consegue calcular a nota (no incidente, erro 504) |
| Ação de resposta | Coletar `docker ps -a`, logs do proxy e do web e `inspect`; corrigir rede, pausa ou parada; validar HTTP 200 (ver `RUNBOOK.md`) |

## Item 7. Planilha de custos e controle de ociosidade

**Serviços efetivamente usados na nuvem (Render, plano gratuito):**

| Serviço | Plano | US$/mês | Risco de ociosidade ou cobrança | Contenção |
|---|---|---|---|---|
| Web Service (Docker) | Free, 0,1 CPU, 512 MB | 0,00 | Dorme após 15 min sem acesso; disco efêmero | Não migrar para plano pago |
| PostgreSQL | Free | 0,00 | **Expira em 5/1/2027** e é apagado; sem backup | Backup com `pg_dump`; apagar após a avaliação |
| Key Value (cache) | Free | 0,00 | Sem persistência | Só cache, nada se perde |
| **Total** | | **0,00** | | |

**Estimativa da arquitetura planejada em VM (AWS, `us-east-1`, 730 h/mês):**

| Recurso | Configuração | US$/mês |
|---|---|---|
| EC2 | t3.micro (2 vCPU, 1 GiB) | 7,59 |
| EBS gp3 | 20 GB | 1,60 |
| IPv4 público | 1 endereço | 3,65 |
| Snapshot EBS | até 20 GB | 1,00 (estimativa) |
| S3 Standard | 5 GB | 0,12 |
| **Total** | | **13,96** |

Evitados: NAT Gateway (cerca de US$ 32,85/mês) e Application Load Balancer (a partir de cerca de
US$ 16,43/mês), desnecessários para este volume. Gatilho de orçamento: teto de US$ 25/mês, com
alerta em 70% e em 100%.

---

# Parte 2: Disponibilidade, desempenho e otimização

## Item 8. Mapeamento de pontos únicos de falha (SPOF)

```mermaid
flowchart LR
    U["Usuário"] --> H
    subgraph H["SPOF 1: host único (1 VM, 1 disco, 1 zona)"]
        P["SPOF 2: proxy Nginx"] --> W["SPOF 3: web_app"]
        W --> A["SPOF 4: calculadora_api"]
        A -.->|"best-effort"| DB[("Postgres")]
        A -.->|"best-effort"| R[("Redis")]
        A -.->|"best-effort"| M[("MinIO")]
    end
    classDef spof fill:#fde8e8,stroke:#b42318,color:#000
    classDef degrada fill:#fff4d6,stroke:#b7791f,color:#000
    class P,W,A spof
    class DB,R,M degrada
```

| Componente | O que acontece se cair | Efeito para o usuário | Impacto |
|---|---|---|---|
| Host (VM, disco, zona) | Tudo para | Indisponibilidade total | **Crítico** |
| `radar-proxy` (Nginx) | Nada chega à aplicação | Indisponibilidade total | **Crítico** |
| `radar-enem-web` | Proxy responde 502/504 | Indisponibilidade total | **Crítico** |
| `radar-enem-calculadora` | `/health` retorna 503 e o cálculo falha | Indisponibilidade da função principal | **Crítico** |
| PostgreSQL | A API calcula, mas não grava o histórico | Degradação | Alto para durabilidade |
| Redis | Todo cálculo é refeito (sem cache) | Mais lento | Baixo |

**Mitigações avaliadas (custo × benefício):**

| Opção | Custo mensal | Decisão |
|---|---|---|
| Monitor externo de `/health` | US$ 0 | Adotar |
| Duas réplicas do `web_app` | US$ 0 de infraestrutura | Adotar |
| Reinício automático (`restart: unless-stopped`) | US$ 0, já implementado | Já existe |
| Snapshot + recuperação a frio | US$ 1,00 | Adotar |
| Segunda instância em outra zona + balanceador | ≈ US$ 25,62 a mais (total ≈ US$ 39,58, acima do teto de US$ 25) | Descartar |

**Teste de falha por componente** (um de cada vez, pelo proxy):

![Teste de falha por componente e tabela de resumo](prints/14_spof_testes.png)

*Teste de falha por componente e tabela de resumo*

| Componente parado | `/health` | Cálculo |
|---|---|---|
| Redis | 200 | 200, sem cache |
| PostgreSQL | 200 | 200, `postgres: false` |
| `calculadora_api` | 503 | 503 |
| `web_app` | 502 | 502 |

## Item 9. Consulta representativa definida

Rota crítica: **`POST /exibir_nota`**. É a função principal do Radar ENEM e atravessa as quatro
camadas. Em cada pedido sem cache, a API calcula a média das notas (com 50 ms de latência
simulada), grava o resultado no PostgreSQL, exporta um JSON para o MinIO e guarda o valor no
Redis (TTL de 300 s).

## Item 10. Medição de linha de base (antes)

Carga: 200 requisições por rodada, 10 threads, 20 conjuntos fixos de notas, 1 rodada de
aquecimento descartada e 3 medidas. Cenário "antes": sem cache e `web_app` com 0,5 CPU.

| Rodada | Média (ms) | p95 (ms) | Máx. (ms) | Req/s | CPU pico web_app |
|---|---|---|---|---|---|
| 1 | 109,0 | 160,8 | 181,5 | 89,7 | 39,0% |
| 2 | 115,9 | 180,0 | 336,0 | 83,5 | 31,8% |
| 3 | 123,7 | 185,9 | 230,4 | 78,7 | 32,7% |
| **Mediana** | **115,9** | **180,0** | **230,4** | **83,5** | **32,7%** |

## Item 11. Melhoria técnica aplicada

1. **Cache de resultados no Redis** (`Aula13/app/main.py`): chave = hash das notas ordenadas;
   em acerto, a API responde sem calcular, gravar no banco nem exportar para o MinIO.
2. **Ajuste de instância:** limite de CPU do `web_app` de 0,5 para 1,0 (`WEB_CPUS` no
   `docker-compose.yml`).

O cache já existia na arquitetura; a linha de base foi obtida desligando-o por configuração
(`CACHE_ATIVO=false`).

## Item 12. Comparativo antes × depois

| Métrica | ANTES (sem cache, web 0,5 CPU) | CACHE (web 0,5 CPU) | CACHE + CPU (web 1,0 CPU) |
|---|---|---|---|
| Latência média | 115,9 ms | 109,1 ms (−6%) | **62,9 ms (−46%)** |
| Latência p95 | 180,0 ms | 189,1 ms (+5%) | **126,7 ms (−30%)** |
| Vazão | 83,5 req/s | 89,2 req/s (+7%) | **154,1 req/s (+85%)** |
| CPU pico `web_app` | 32,7% | 51,2% | 51,0% |
| CPU pico calculadora | 48,3% | 27,8% (−43%) | 28,6% (−41%) |
| Respostas vindas do cache | 0% | 90% | 90% |
| Erros | 0 | 0 | 0 |

![Execução do experimento nos três cenários e tabela comparativa](prints/15_desempenho.png)

*Execução do experimento nos três cenários e tabela comparativa*

**Análise de impacto, desempenho × custo:** o cache sozinho não melhorou a latência (a
diferença está dentro do ruído de cerca de ±7% entre rodadas idênticas), mas cortou o CPU da
calculadora em cerca de 43%. O gargalo era o `web_app` limitado a 0,5 CPU: dobrar o limite elevou
a vazão em 85% e reduziu a latência média em 46%. O custo de infraestrutura é nenhum: o cache usa
a memória que o Redis já reserva e o limite de CPU é só configuração.

**Revisão arquitetural final:** o gargalo se deslocou da calculadora para o `web_app`. Se for
preciso mais capacidade, a opção mais barata é a segunda réplica do `web_app` (mitigação do
item 8), e só depois escalar a instância.

---

# Parte 3: Base arquitetural, persistência e produção

## Item 13. URL pública funcional e processo de deploy

**URL:** https://radar-enem-onfz.onrender.com, hospedada no **Render** (PaaS, plano gratuito).

Processo: um `git push` na branch conectada dispara o build da imagem
`Aula13/render/Dockerfile` e o deploy. Variáveis de ambiente configuradas no painel (nada no
repositório): `DATABASE_URL`, `REDIS_URL`, `HISTORICO_TOKEN`, `INIT_DB`, `AMBIENTE` e
`APP_VERSION`. Passo a passo completo em `DEPLOY.md`.

![Painel do Render com banco, cache e aplicação ativos](prints/18_render_painel.png)

*Painel do Render com banco, cache e aplicação ativos (plano gratuito, Oregon)*

![Health check da aplicação publicada, no navegador](prints/18_render_health_navegador.jpg)

*Health check da aplicação publicada, no navegador*

![Teste externo: health check no celular com dados móveis](prints/18_render_celular.jpg)

*Teste externo: health check aberto no celular com dados móveis (5G), fora da rede local*

![curl no health check e no cálculo](prints/18_render_curl.png)

*`curl` no health check (HTTP 200) e no cálculo, com `postgres: true`*

![Logs do serviço](prints/18_render_logs.png)

*Logs do serviço: conexão com PostgreSQL e Redis e requisições atendidas*

## Item 14. Arquitetura final e justificativa de serviços

```mermaid
flowchart LR
    U["Usuário"] -->|"HTTPS"| E["Borda do Render<br/>(TLS, URL pública)"]
    subgraph SVC["Web Service (1 container, plano gratuito)"]
        W["web_app (Flask + gunicorn)<br/>porta $PORT"] -->|"127.0.0.1:8001"| A["calculadora_api (FastAPI)"]
    end
    E --> W
    A --> DB[("Render Postgres<br/>schemas analytics e app")]
    A --> K[("Render Key Value<br/>cache")]
```

| Opção | Modelo | Decisão |
|---|---|---|
| VM em nuvem (AWS, Oracle, etc.) | IaaS | Descartada: exige cadastro com cartão |
| **Render (serviço web + Postgres + Key Value)** | **PaaS** | **Escolhida**: plano gratuito, TLS e URL pública automáticos, deploy direto do GitHub |
| Funções serverless (Vercel, Cloudflare) | Serverless | Descartada: exigiria reescrever a aplicação, que mantém estado em Postgres e Redis |
| GitHub Pages | Hospedagem estática | Descartada: não executa Flask, FastAPI nem banco |

**Riscos técnicos:** o serviço dorme após 15 minutos sem acesso (a primeira requisição demora
cerca de 1 minuto), o disco é efêmero, o Postgres gratuito expira em 30 dias (5/1/2027) e a
instância tem 512 MB de memória e CPU compartilhada.

| Local (compose) | Render |
|---|---|
| 6 containers, 4 redes internas | 1 container de aplicação + banco e cache gerenciados |
| Nginx como entrada única | Borda do Render (TLS e proxy) |
| MinIO para exportações | Não existe no Render |
| Conta `radar_backend` só com `SELECT` e `INSERT` | Usuário único do banco gerenciado |

## Item 15. Armazenamento, camadas de dados, volumetria e retenção

| Camada | Estado | Conteúdo | Serviço de armazenamento | Acesso |
|---|---|---|---|---|
| `raw` | Planejada | Arquivos originais dos microdados | Bucket de objetos com versionamento | Eng. de Dados: leitura e escrita |
| `processed` | Planejada | Dados limpos em formato colunar | Bucket de objetos | Eng. de Dados: leitura e escrita |
| `analytics` | Implementada | Estatísticas por área (`analytics.estatisticas_area`) | PostgreSQL, schema `analytics` | Aplicação: somente `SELECT` |
| `app` | Implementada | Histórico de cálculos (`app.resultados`) | PostgreSQL, schema `app` | Aplicação: `SELECT` e `INSERT` |

| Camada | Volumetria estimada | Retenção proposta | Custo |
|---|---|---|---|
| `raw` | Até ~5 GB | Indefinida, com versionamento | Até US$ 0,12/mês (S3, 5 GB) |
| `processed` | Menos de 1 GB | Pode ser regerada a partir do `raw` | Incluído no S3 |
| `analytics` | Poucos KB | Substituída a cada carga | US$ 0 (no banco) |
| `app` | ~30 MB para 100 mil cálculos (premissa) | 12 meses; depois arquivar ou anonimizar | US$ 0 (no banco) |

Medido: backup de `app.resultados` com 1620 linhas ficou em 53.309 bytes (dump comprimido).
Detalhes em `DADOS.md`.

## Item 16. Documentação operacional (RUNBOOK)

O `Aula13/RUNBOOK.md` contém: descrição do serviço, pré-requisitos, variáveis de ambiente (sem
senhas), comandos de inicialização, health check, consulta de logs, monitoramento, portas
expostas, atualização e rollback, backup e recuperação, e o passo a passo de "o que fazer quando
cair".

![Os seis containers em execução e saudáveis](prints/13_stack_saudavel.png)

*Os seis containers em execução e saudáveis; só o proxy publica porta no host*

**Atualização e rollback testados** (versão `v5` e volta para `v4`):

![Atualização para a versão v5](prints/17_rollback_v5.png)

*Atualização para a versão v5: imagens construídas e `/health` com `versao: v5`*

![Rollback para a versão v4](prints/17_rollback_v4.png)

*Rollback para a versão v4: `/health` com `versao: v4` e imagens `:v4` em execução*

## Item 17. Plano de backup e recuperação

| Dado | Como é protegido |
|---|---|
| PostgreSQL | `pg_dump` em formato custom, diário, mantendo os 7 últimos |
| Arquivos do MinIO | Cópia do volume (opcional; são exportações regeneráveis a partir do banco) |
| Redis | Não é copiado (só cache) |
| `.env` | Guardado fora do repositório e fora do host |

Procedimento de backup e de restauração (do `RUNBOOK.md`):

```bash
# backup
docker exec radar-enem-postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > backups/radar-$(date +%Y%m%d-%H%M%S).dump

# restauração (com a API parada)
docker stop radar-enem-calculadora
docker exec -i radar-enem-postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < backups/radar-<data>.dump
docker start radar-enem-calculadora
```

**Teste executado:** backup de 1620 linhas, perda simulada (todas as linhas apagadas),
restauração e conferência. A contagem voltou a 1620, e a conta `radar_backend` manteve
`SELECT` e `INSERT` sem `DELETE` e `UPDATE`.

![Backup, perda simulada e restauração do PostgreSQL](prints/16_backup_restore.png)

*Backup, perda simulada e restauração do PostgreSQL*

## Item 18. Limpeza de recursos ociosos

O painel do Render mostra apenas os três recursos necessários ao Radar ENEM, todos ativos e
em uso, sem instâncias de teste, volumes soltos nem serviços sem uso:

![Painel do Render: banco, cache e aplicação](prints/18_render_painel.png)

*Painel do Render: banco, cache e aplicação, todos em uso e no plano gratuito*

As imagens locais `v5`, criadas no teste de rollback, ficam só na máquina de desenvolvimento e
não geram custo.
