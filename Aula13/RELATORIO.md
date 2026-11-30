# Operação Blindagem & War Room: Radar ENEM

**Unidade curricular:** Computação em Nuvem (4ª fase CDIA)
**Equipe:** João Vitor Lucas Schmidt, Lucas Jahn, Filipe e Bernardo
**Repositório:** https://github.com/Joojizitos65/computacao_nuvem (pasta `Aula13/`)
**URL pública:** pendente (entrega final)

> **Situação deste documento:** código e configuração estão prontos. Os campos marcados
> com **[EXECUTAR]** dependem da execução em um computador com Docker e só devem ser
> preenchidos com saídas reais.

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
| 9001 / 22 | Console MinIO / SSH | Não existe | Removidos da exposição |

No laboratório o tráfego é HTTP. Na publicação, o HTTPS (443) deve terminar na entrada pública.

## 2. Isolamento de dados e banco (item 2)

- `frontend-net`, `app-net` e `backend-net` usam `internal: true`.
- PostgreSQL, Redis e MinIO não têm `ports:` e ficam só na `backend-net`.
- PostgreSQL e Redis exigem senha; a API conecta no banco com a conta `radar_backend`.
- Containers de proxy, web e API: sistema de arquivos somente leitura, `cap_drop: ALL`,
  `no-new-privileges` e limites de CPU e memória.

Evidências: **[EXECUTAR]** `evidencias/04_portas_e_redes.txt` (portas `BLOQUEADO`, `Internal=true`)
e `evidencias/05_imagem_docker.txt` (nenhum valor do `.env` nas imagens).

## 3. Zero credenciais no repositório (item 3)

| Controle | Implementação |
|---|---|
| Varredura do histórico | `gitleaks detect --log-opts=--all` |
| Barreira antes do commit | `.githooks/pre-commit` com `gitleaks protect --staged`; bloqueia também se a ferramenta faltar |
| Regra adicional | `.gitleaks.toml` bloqueia o formato de chave AWS, inclusive a de exemplo |
| `.env` fora do Git | `.gitignore` na raiz, validado com `git check-ignore -v` |
| Modelo de variáveis | `.env.example` apenas com nomes |

**Achado da inspeção manual do histórico (`git log -p`):** senhas padrão de laboratório
foram versionadas.

| Commit | Arquivo | O que havia | Situação |
|---|---|---|---|
| `40f7472` | `Aula08/docker-compose.yml` | Valores padrão de senha do PostgreSQL e do MinIO | Removidos dos arquivos atuais; permanecem no histórico |
| `6a9d32c` | `Aula11/radar-enem-network/docker-compose.yml` | Senha do PostgreSQL do guia da aula | Removida do arquivo atual; permanece no histórico |

Nenhum arquivo `.env`, `.pem` ou `.key` aparece no histórico. Uma varredura do `gitleaks`
sem achados **não** prova que essas senhas não existem: senhas simples podem não casar com
as regras. Ver o plano de correção (P1).

Evidências: **[EXECUTAR]** `01_gitleaks_historico.txt`, `02_precommit_bloqueio.txt`, `03_env_protegido.txt`.

## 4. IAM e matriz de permissões (item 4)

Regra geral: sem conta root no uso diário, MFA nas contas humanas e conta de serviço própria
para a aplicação. A divisão de papéis entre os integrantes é uma proposta a confirmar.

| Identidade / papel | Responsável | Recursos autorizados | Acesso mínimo | Negado explicitamente | Justificativa |
|---|---|---|---|---|---|
| Admin / Ops | João Vitor | Provedor, segredos, deploy | Gerenciar deploy e variáveis | Alterar ou apagar dados brutos do ENEM | Quem publica não precisa mexer nos dados |
| Dev Backend | Lucas Jahn | Repositório e logs | Push em branch, leitura de logs | Banco de produção e segredos | Código e diagnóstico não exigem dados nem senhas |
| Eng. de Dados | Filipe | Camadas `raw` e `processed` | Leitura e escrita de datasets | Firewall, políticas IAM, billing | Trabalha só nos dados |
| SRE / FinOps (leitura) | Bernardo | Métricas, logs, painel de custos | Somente leitura e alertas | Deploy, segredos, escrita em dados | Observar não exige alterar |
| App Service Account `radar_backend` | Serviço | Schemas `analytics` e `app` | `SELECT` em `analytics`; `SELECT` e `INSERT` em `app.resultados` | `UPDATE`, `DELETE`, `DROP`, DDL e escrita em disco do container | O `INSERT` é a única escrita: grava o histórico de cálculos |

A conta de serviço está implementada em `db/01-init.sh`. A matriz das contas humanas é a
política proposta para a nuvem. Evidência: **[EXECUTAR]** `evidencias/06_iam_banco.txt`.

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

### Auditoria anti-BOLA (OWASP API1)

Sim: `/historico` entregava os resultados salvos sem autenticação e aceitava qualquer `limite`.
Agora exige `X-Admin-Token` e limita a 50 itens; a documentação da API fica desligada em produção.
Rotas públicas restantes: `/`, `/health` e `POST /exibir_nota`, com entrada validada.

Evidência: **[EXECUTAR]** `evidencias/07_anti_bola.txt`.

### Plano de correção

| ID | Pendência ou achado | Ação | Situação |
|---|---|---|---|
| P1 | Senhas de laboratório no histórico Git | Nunca reutilizar os valores; reescrever o histórico com `git filter-repo --replace-text` e force push, combinado com o grupo | Pendente |
| P2 | API usa o usuário administrador do MinIO | Criar usuário restrito ao bucket `radar-exports` | Pendente |
| P3 | Sem HTTPS | Terminar TLS na entrada pública | Pendente (publicação) |
| P4 | `/historico` sem autenticação | Token administrativo e limite de 50 | Corrigido no código |
| P5 | Senhas padrão nos arquivos compose | Variáveis obrigatórias e `.env.example` | Corrigido |
| P6 | Rede única e MinIO publicado no host | Quatro redes e somente o proxy publicado | Corrigido no código |
| P7 | Lista de notas vazia gerava erro 500 | Validação com resposta 422 e log | Corrigido no código |
| P8 | Servidor de desenvolvimento do Flask | gunicorn | Corrigido no código |
| P9 | Arquivos `.pyc` versionados | Removidos do índice e ignorados | Corrigido |

---

## 5. Logs, métricas e falha (item 5)

### 5.1 Repouso x rajada de 200 requisições / 10 threads

Rotas usadas: `/health`, `/`, `POST /exibir_nota` (válido e inválido),
`/rota-inexistente-404` e `/historico` sem token.

| Métrica | Repouso | Durante a rajada | Diagnóstico técnico |
|---|---|---|---|
| CPU (%) | [EXECUTAR] | [EXECUTAR] | [EXECUTAR] |
| Memória (usada / limite) | [EXECUTAR] | [EXECUTAR] | [EXECUTAR] |
| NET I/O | [EXECUTAR] | [EXECUTAR] | [EXECUTAR] |
| Latência média / p95 (ms) | n/a | [EXECUTAR] | [EXECUTAR] |
| HTTP 2xx / 4xx / 5xx | n/a | [EXECUTAR] | [EXECUTAR] |

Logs de sucesso e erro: **[EXECUTAR]** `evidencias/11_logs.txt`.

### 5.2 Relatório do incidente (caos)

| Campo | Registro |
|---|---|
| Quem injetou / quem atendeu | [EXECUTAR] |
| Detecção (status do `/health`) | [EXECUTAR] |
| Evidência que comprovou | [EXECUTAR] (linha de log ou saída de comando) |
| Causa raiz | [EXECUTAR] |
| Ação de recuperação | [EXECUTAR] |
| Validação | [EXECUTAR] |
| MTTR | [EXECUTAR] |

## 6. Alerta operacional (item 6)

| Campo | Especificação |
|---|---|
| Métrica monitorada | Status HTTP de `GET /health` pelo proxy |
| Limiar e janela | Diferente de 200 em 3 verificações seguidas, a cada 30 s |
| Impacto no usuário | Não consegue calcular a nota |
| Ação imediata | Coletar `docker ps -a`, logs e `inspect`; identificar rede, pausa ou parada; corrigir; validar HTTP 200 (ver `RUNBOOK.md`) |

## 7. Custos e ociosidade (item 7)

Cenário planejado: uma instância EC2 em `us-east-1` rodando o Docker Compose, 730 h/mês.
Preços sob demanda consultados em 30/11/2026, em dólar, sem impostos. Confirmar na
[calculadora da AWS](https://calculator.aws) antes de contratar.

| Serviço / recurso | Camada | Tier / configuração | US$/mês | Risco de ociosidade ou cobrança | Contenção |
|---|---|---|---|---|---|
| EC2 | Aplicação e dados | t3.small (2 vCPU, 2 GiB) | 15,18 | Instância ociosa 24/7 | Desligar fora de uso |
| EBS gp3 | Disco | 20 GB | 1,60 | Volume órfão após apagar a instância | Excluir junto com a instância e revisar toda semana |
| IPv4 público | Rede | 1 endereço | 3,65 | Cobrado mesmo sem uso | Liberar IPs sem uso |
| Snapshot EBS | Backup | até 20 GB | 1,00 (estimativa não verificada) | Snapshots acumulados | Reter só os 7 últimos |
| S3 Standard | Backup e arquivos | 5 GB | 0,12 | Versões antigas acumuladas | Regra de ciclo de vida |
| Tráfego de saída | Rede | até 100 GB | 0,00 | Excedente cobrado por GB | Alerta de tráfego |
| **Total** | | | **21,55** | | |

**Evitados:** NAT Gateway (cerca de US$ 32,85/mês mais tráfego) e Application Load Balancer
(a partir de cerca de US$ 16,43/mês mais LCU), desnecessários para este volume.

**Gatilho de orçamento:** teto de US$ 35/mês, com alerta em 70% (US$ 24,50) e em 100%.

**Dimensionamento:** a soma dos limites de memória do compose é de cerca de 1,5 GiB, o que cabe
em 2 GiB com pouca folga. Conclusão sobre super ou subdimensionamento:
**[EXECUTAR]** comparar com o pico medido na seção 5.1.

Fontes: [t3.small (agregador)](https://www.economize.cloud/resources/aws/pricing/ec2/t3.small),
[Amazon VPC](https://aws.amazon.com/vpc/pricing/), [Amazon EBS](https://aws.amazon.com/ebs/pricing),
[S3 (terceiro)](https://upstash.com/blog/aws-s3-pricing-explained-2026),
[tráfego de saída](https://www.cloudflare.com/learning/cloud/what-is-aws-data-transfer-pricing/).

---

## Contribuição individual

| Integrante | Camada sob responsabilidade | Commits |
|---|---|---|
| João Vitor Lucas Schmidt | Operação e deploy | [preencher] |
| Lucas Jahn | Backend | [preencher] |
| Filipe | Dados | [preencher] |
| Bernardo | Observabilidade e custos | [preencher] |
