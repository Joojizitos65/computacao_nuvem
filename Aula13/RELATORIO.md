# Operação Blindagem & War Room: Radar ENEM

**Unidade curricular:** Computação em Nuvem (4ª fase CDIA)<br>
**Equipe:** João Vitor Lucas Schmidt, Lucas Jahn, Filipe e Bernardo<br>
**Repositório:** https://github.com/Joojizitos65/computacao_nuvem (pasta `Aula13/`)<br>
**URL pública:** pendente (entrega final)

**Ambiente de execução:** 30/11/2026, Windows 11, Docker Desktop (Engine 29.10.1, Compose
v5.8.1), gitleaks v8.30.1 em container. Todos os resultados abaixo são saídas reais,
guardadas em [`evidencias/`](./evidencias/).

## Resumo

| Item | Verificação | Resultado |
|---|---|---|
| 1 e 2 | Portas de banco, cache, arquivos e API a partir do host | Todas `BLOQUEADO`; só a 5000 aberta |
| 3 | gitleaks no histórico (após triagem) e commit com chave fictícia | Sem achados; commit bloqueado |
| 4 | Conta `radar_backend` e rotas protegidas | `DELETE`, `UPDATE`, `DROP` e DDL negados |
| 5 | Rajada de 200 requisições / 10 threads | p95 de 99,7 ms; nenhum 5xx |
| 5 | Incidente injetado | Recuperado em 11 s (plantão automatizado) |
| 6 | Alerta operacional | Especificado |
| 7 | Custos | Estimativa revisada de US$ 21,55 para US$ 13,96 por mês |

Pendência crítica: senhas de laboratório continuam no histórico Git (plano de correção, P1).

---

## 1. Segregação de rede e portas mínimas (item 1)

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

No laboratório o tráfego é HTTP. Na publicação, o HTTPS (443) deve terminar na entrada pública.

## 2. Isolamento de dados e banco (item 2)

Redes inspecionadas (`04_portas_e_redes.txt`):

```text
radar-enem_public-net   | Internal=false | radar-proxy
radar-enem_frontend-net | Internal=true  | radar-proxy radar-enem-web
radar-enem_app-net      | Internal=true  | radar-enem-web radar-enem-calculadora
radar-enem_backend-net  | Internal=true  | radar-enem-postgres radar-enem-redis radar-enem-minio radar-enem-calculadora

Teste de conexão a partir do host (127.0.0.1):
  5432  PostgreSQL      BLOQUEADO (OK)
  6379  Redis           BLOQUEADO (OK)
  9000  MinIO API       BLOQUEADO (OK)
  9001  MinIO console   BLOQUEADO (OK)
  8001  Calculadora     BLOQUEADO (OK)
  5000  Proxy web       ABERTO (esperado)
```

![Redes internas e teste negativo de portas](prints/02_redes_e_portas_bloqueadas.png)

*Redes internas e teste negativo de portas*

O computador de teste tem um PostgreSQL próprio do Windows na porta 5432. Ele foi parado
durante o teste e religado depois, para que o resultado refletisse somente o Radar ENEM.

- PostgreSQL e Redis exigem senha; a API conecta no banco com a conta `radar_backend`.
- Proxy, web e API: sistema de arquivos somente leitura, `cap_drop: ALL`,
  `no-new-privileges` e limites de CPU e memória.
- Imagens (`05_imagem_docker.txt`): os 5 valores sensíveis do `.env` foram comparados com o
  histórico e a configuração das duas imagens; **nenhum encontrado**. As linhas com `key`
  são da imagem oficial do Python (chave pública GPG, mascarada na evidência).

## 3. Zero credenciais no repositório (item 3)

| Controle | Implementação | Resultado |
|---|---|---|
| Varredura do histórico | `gitleaks detect --log-opts=--all` | 4 commits, `no leaks found` |
| Barreira antes do commit | `.githooks/pre-commit` com `gitleaks protect --staged` | `leaks found: 1`, commit bloqueado |
| Regra adicional | `.gitleaks.toml` bloqueia o formato de chave AWS, inclusive a de exemplo | Regra `radar-aws-access-key-id` acionada |
| `.env` fora do Git | `git check-ignore -v Aula13/.env` | `.gitignore:2:.env` |
| Modelo de variáveis | `.env.example` apenas com nomes | Versionado |

![Varredura do histórico sem achados, após a triagem](prints/03_gitleaks_sem_achados.png)

*Varredura do histórico sem achados, após a triagem*

![Commit com chave fictícia bloqueado pelo pre-commit](prints/04_commit_bloqueado.png)

*Commit com chave fictícia bloqueado pelo pre-commit*

![Arquivo .env ignorado pelo Git](prints/05_env_protegido.png)

*Arquivo .env ignorado pelo Git*

### Triagem dos achados

A primeira varredura (`01a_gitleaks_antes_da_triagem.txt`) apontou 6 achados da regra
`generic-api-key`. As 6 linhas foram conferidas uma a uma: todas são o endereço interno
`http://calculadora_api:8001/api/...` (nas Aulas 07, 08 e 13), que a regra confunde com uma
chave. Foi criada uma exceção restrita a esse valor, e a nova varredura não teve achados.

### Achado da inspeção manual do histórico

O `gitleaks` **não** apontou o item abaixo, encontrado com `git log -p`:

| Commit | Arquivo | O que havia | Situação |
|---|---|---|---|
| `40f7472` | `Aula08/docker-compose.yml` | Valores padrão de senha do PostgreSQL e do MinIO | Removidos dos arquivos atuais; permanecem no histórico |
| `6a9d32c` | `Aula11/radar-enem-network/docker-compose.yml` | Senha do PostgreSQL do guia da aula | Removida do arquivo atual; permanece no histórico |

Nenhum arquivo `.env`, `.pem` ou `.key` aparece no histórico.

## 4. IAM e matriz de permissões (item 4)

Regra geral: sem conta root no uso diário, MFA nas contas humanas e conta de serviço própria
para a aplicação.

| Identidade / papel | Responsável | Recursos autorizados | Acesso mínimo | Negado explicitamente | Justificativa |
|---|---|---|---|---|---|
| Admin / Ops | João Vitor | Provedor, segredos, deploy | Gerenciar deploy e variáveis | Alterar ou apagar dados brutos do ENEM | Quem publica não precisa mexer nos dados |
| Dev Backend | Lucas Jahn | Repositório e logs | Push em branch, leitura de logs | Banco de produção e segredos | Código e diagnóstico não exigem dados nem senhas |
| Eng. de Dados | Filipe | Camadas `raw` e `processed` | Leitura e escrita de datasets | Firewall, políticas IAM, billing | Trabalha só nos dados |
| SRE / FinOps (leitura) | Bernardo | Métricas, logs, painel de custos | Somente leitura e alertas | Deploy, segredos, escrita em dados | Observar não exige alterar |
| App Service Account `radar_backend` | Serviço | Schemas `analytics` e `app` | `SELECT` em `analytics`; `SELECT` e `INSERT` em `app.resultados` | `UPDATE`, `DELETE`, `DROP`, DDL e escrita em disco do container | O `INSERT` é a única escrita: grava o histórico de cálculos |

A matriz das contas humanas é a política proposta para a nuvem. A conta de serviço está
implementada em `db/01-init.sh` e foi testada (`06_iam_banco.txt`):

```text
SELECT em analytics.estatisticas_area   PERMITIDO
SELECT em app.resultados                PERMITIDO
DELETE FROM app.resultados              ERROR: permission denied for table resultados
UPDATE app.resultados                   ERROR: permission denied for table resultados
DROP TABLE app.resultados               ERROR: must be owner of table resultados
DELETE FROM analytics.estatisticas_area ERROR: permission denied for table estatisticas_area
CREATE TABLE app.invasao                ERROR: permission denied for schema app
touch /app/teste_escrita (container)    Read-only file system
```

![Conta radar_backend: leitura permitida, alteração e exclusão negadas](prints/06_permissoes_no_banco.png)

*Conta radar_backend: leitura permitida, alteração e exclusão negadas*

### Regra de Deny explícito

```json
{ "Version": "2012-10-17", "Statement": [{
  "Sid": "DevNaoApagaBancoNemProcessed", "Effect": "Deny",
  "Action": ["rds:DeleteDB*", "s3:DeleteObject*", "s3:DeleteBucket", "s3:PutLifecycleConfiguration"],
  "Resource": ["arn:aws:rds:*:*:db:radar-enem*", "arn:aws:rds:*:*:cluster:radar-enem*",
    "arn:aws:s3:::radar-enem-processed", "arn:aws:s3:::radar-enem-processed/*"],
  "Condition": { "StringEquals": { "aws:PrincipalTag/papel": "dev" } }
}]}
```

No IAM da AWS, um `Deny` explícito prevalece sobre qualquer `Allow`. A ação
`PutLifecycleConfiguration` é negada para impedir exclusão indireta por regra de expiração.
A política não foi aplicada em uma conta AWS.

### Auditoria anti-BOLA (OWASP API1)

Sim: `/historico` entregava os resultados salvos sem autenticação e aceitava qualquer `limite`.
Agora exige `X-Admin-Token` e limita a 50 itens; a documentação da API fica desligada em produção.
Rotas públicas restantes: `/`, `/health` e `POST /exibir_nota`, com entrada validada.

| Requisição (`07_anti_bola.txt`) | Resposta |
|---|---|
| `GET /historico` sem token ou com token errado | 401 |
| `GET /historico?limite=999999` com token correto | 200; o código limita a 50 (havia 3 itens na base) |
| `GET /docs`, `/openapi.json`, `/api/historico` pelo proxy | 404 |
| `GET /docs` e `/openapi.json` direto na calculadora | 404 |

![Auditoria das rotas](prints/07_rotas_protegidas.png)

*Auditoria das rotas*

### Plano de correção

| ID | Pendência ou achado | Ação | Situação |
|---|---|---|---|
| P1 | Senhas de laboratório no histórico Git | Nunca reutilizar os valores; reescrever o histórico com `git filter-repo --replace-text` e force push, combinado com o grupo | **Pendente** (antes da entrega final) |
| P2 | API usa o usuário administrador do MinIO | Criar usuário restrito ao bucket `radar-exports` | Pendente |
| P3 | Sem HTTPS | Terminar TLS na entrada pública | Pendente (publicação) |
| P4 | `/historico` sem autenticação | Token administrativo e limite de 50 | Corrigido e verificado |
| P5 | Senhas padrão nos arquivos compose | Variáveis obrigatórias e `.env.example` | Corrigido |
| P6 | Rede única e MinIO publicado no host | Quatro redes e somente o proxy publicado | Corrigido e verificado |
| P7 | Lista de notas vazia gerava erro 500 | Validação com resposta 422 e log | Corrigido e verificado |
| P8 | Servidor de desenvolvimento do Flask | gunicorn | Corrigido e verificado |
| P9 | Arquivos `.pyc` versionados | Removidos do índice e ignorados | Corrigido |
| P10 | Imagem `minio/minio` indisponível no Docker Hub (a stack não subia) | Imagem da Chainguard fixada por digest | Corrigido e verificado |
| P11 | Os 2 processos da API criavam o bucket ao mesmo tempo e um ficava sem armazenamento de arquivos | Tratar o erro de bucket já existente | Corrigido e verificado |

---

## 5. Logs, métricas e falha (item 5)

### 5.1 Repouso x rajada de 200 requisições / 10 threads

Rotas usadas: `/health`, `/`, `POST /exibir_nota` (válido e inválido),
`/rota-inexistente-404` e `/historico` sem token. A rajada foi repetida 9 vezes para dar
tempo de coletar o `docker stats`; latência e status são os da primeira.

| Métrica | Repouso | Durante a rajada (pico) | Diagnóstico técnico |
|---|---|---|---|
| CPU web_app | 0,02% | 50,85% | Chegou ao limite de 0,5 CPU: provável gargalo |
| CPU proxy / calculadora / banco | 0,00 / 0,39 / 0,00% | 15,82 / 15,68 / 7,15% | Folga; banco quase ocioso por causa do cache |
| Memória web_app | 67,19 / 192 MiB | 71,15 / 192 MiB | Estável, sem pressão |
| Memória calculadora | 154,3 / 512 MiB | 155,2 / 512 MiB | Estável |
| Memória proxy / banco | 10,02 / 35,88 MiB | 14,29 / 35,89 MiB | Estável; nenhum `OOMKilled` |
| NET I/O proxy (acumulado) | 25 kB / 26,6 kB | 1,98 MB / 2,33 MB | Cresce com o volume de requisições |
| Latência média / p95 | n/a | 46,1 ms / 99,7 ms | Máxima de 114,2 ms, bem abaixo do timeout de 5 s |
| HTTP 2xx / 4xx / 5xx | n/a | 101 / 99 / 0 | Os 4xx são os provocados: 33 de cada (401, 404, 422); nenhuma falha de conexão |

Limitação: o corpo do `POST` é sempre o mesmo, então a rajada mede principalmente o caminho
com cache. Evidências: `08_stats_repouso_e_carga.txt`, `09_resultado_carga.txt`,
`10_tabela_metricas.md`.

![Resultado da rajada de 200 requisições](prints/08_resultado_carga.png)

*Resultado da rajada de 200 requisições*

![Consumo em repouso e durante a rajada](prints/09_repouso_x_carga.png)

*Consumo em repouso e durante a rajada*

### 5.2 Logs de sucesso e de erro (`11_logs.txt`)

```text
"POST /exibir_nota HTTP/1.0" 200 93
"GET /health HTTP/1.0" 200 103
WARNING [web_app] POST /exibir_nota -> 422: Informe de 1 a 10 notas entre 0 e 1000.
WARNING [web_app] GET /historico -> 401: Nao autorizado.
"GET /rota-inexistente-404 HTTP/1.0" 404 207
```

![Logs reais de requisições com sucesso e com erro](prints/10_logs_sucesso_e_erro.png)

*Logs reais de requisições com sucesso e com erro*

### 5.3 Relatório do incidente (`12_incidente.txt`)

| Campo | Registro |
|---|---|
| Quem injetou / quem atendeu | Falha sorteada pelo script `caos.py`; plantão feito pelo assistente de IA Claude Code, sem conhecer o sorteio |
| Detecção (19:35:09) | `GET /health` respondeu **HTTP 504 Gateway Time-out** |
| Investigação | `docker ps -a`: todos `Up (healthy)`. `inspect`: `running \| OOM=false \| Exit=0`. Redes do web: **somente `radar-enem_app-net`** |
| Evidência que comprovou | Log do proxy: `upstream timed out (110: Operation timed out) while connecting to upstream ... http://172.21.0.2:5000/health` |
| Causa raiz | `web_app` desconectado da `frontend-net` (falha A) |
| Ação de recuperação (19:35:17) | `docker network connect --alias web_app radar-enem_frontend-net radar-enem-web` |
| Validação | `GET /health` HTTP 200; nova rajada com a mesma distribuição de status e p95 de 97,6 ms |
| MTTR | **11 s** |

![Detecção do incidente: HTTP 504 com todos os containers em execução](prints/11_incidente_deteccao.png)

*Detecção do incidente: HTTP 504 com todos os containers em execução*

![Health check respondendo HTTP 200 após a recuperação](prints/12_health_200.png)

*Health check respondendo HTTP 200 após a recuperação*

O MTTR é muito baixo porque o plantão foi automatizado; com uma pessoa seria maior.

Aprendizados:

- O container continuou `healthy`, porque o health check do Docker roda dentro dele e não
  passa pela rede. O monitoramento precisa testar o `/health` **pelo proxy**.
- O erro observado foi 504, e não 502: o proxy ainda tinha o endereço antigo em cache e a
  conexão expirou.

## 6. Alerta operacional (item 6)

| Campo | Especificação |
|---|---|
| Métrica monitorada | Status HTTP de `GET /health`, chamado pelo proxy |
| Limiar e janela | Diferente de 200 (ou sem resposta em 5 s) em 3 verificações seguidas, a cada 30 s |
| Impacto no usuário | Não consegue calcular a nota (no incidente, erro 504) |
| Ação imediata | Coletar `docker ps -a`, logs do proxy e do web e `inspect` (estado e redes); corrigir rede, pausa ou parada; validar HTTP 200 (ver `RUNBOOK.md`) |

O alerta está especificado, mas ainda não está automatizado.

## 7. Custos e ociosidade (item 7)

### Dimensionamento a partir das métricas

| Medida | Observado | Instância planejada (t3.small) |
|---|---|---|
| Memória somada dos 6 containers em repouso | cerca de 327 MiB (`13_stats_todos_repouso.txt`) | 2 GiB |
| CPU somada no pico (proxy, web, API e banco) | cerca de 0,9 CPU | 2 vCPU |

**Conclusão:** a arquitetura planejada está **superdimensionada em memória**. A proposta passa
a ser uma `t3.micro` (1 GiB). Ressalvas: a soma dos limites do compose (cerca de 1,5 GiB) é
maior que 1 GiB, a medição não inclui o sistema operacional, o CPU de um notebook não equivale
ao de uma instância T3, e carga contínua consome créditos de CPU. Testar na própria instância e
voltar para `t3.small` se a memória passar de 80% ou os créditos acabarem.

### Estimativa mensal revisada

Uma instância em `us-east-1`, 730 h/mês. Preços sob demanda consultados em 30/11/2026, em
dólar, sem impostos. Confirmar na [calculadora da AWS](https://calculator.aws).

| Serviço / recurso | Camada | Tier / configuração | US$/mês | Risco de ociosidade ou cobrança | Contenção |
|---|---|---|---|---|---|
| EC2 | Aplicação e dados | t3.micro (2 vCPU, 1 GiB) | 7,59 | Instância ociosa 24/7; créditos de CPU excedentes | Desligar fora de uso; alerta de créditos |
| EBS gp3 | Disco | 20 GB | 1,60 | Volume órfão após apagar a instância | Excluir junto com a instância e revisar toda semana |
| IPv4 público | Rede | 1 endereço | 3,65 | Cobrado mesmo sem uso | Liberar IPs sem uso |
| Snapshot EBS | Backup | até 20 GB | 1,00 (estimativa não verificada) | Snapshots acumulados | Reter só os 7 últimos |
| S3 Standard | Backup e arquivos | 5 GB | 0,12 | Versões antigas acumuladas | Regra de ciclo de vida |
| Tráfego de saída | Rede | até 100 GB | 0,00 | Excedente cobrado por GB | Alerta de tráfego |
| **Total** | | | **13,96** | | |

Com `t3.small` (US$ 15,18) o total seria US$ 21,55.

**Evitados:** NAT Gateway (cerca de US$ 32,85/mês mais tráfego) e Application Load Balancer
(a partir de cerca de US$ 16,43/mês mais LCU), desnecessários para este volume.

**Gatilho de orçamento:** teto de US$ 25/mês, com alerta em 70% (US$ 17,50) e em 100%.

Fontes: [t3.micro](https://aws.amazon.com/ec2/instance-types/t3/),
[t3.small (agregador)](https://www.economize.cloud/resources/aws/pricing/ec2/t3.small),
[Amazon VPC](https://aws.amazon.com/vpc/pricing/), [Amazon EBS](https://aws.amazon.com/ebs/pricing),
[S3 (terceiro)](https://upstash.com/blog/aws-s3-pricing-explained-2026),
[tráfego de saída](https://www.cloudflare.com/learning/cloud/what-is-aws-data-transfer-pricing/).

---

## Contribuição individual

| Integrante | Camada sob responsabilidade | Commits |
|---|---|---|
| João Vitor Lucas Schmidt | Operação e deploy | `a32e5c3`, `b84c86b` |
| Lucas Jahn | Backend | [preencher] |
| Filipe | Dados | [preencher] |
| Bernardo | Observabilidade e custos | [preencher] |
