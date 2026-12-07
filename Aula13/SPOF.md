# Pontos únicos de falha (SPOF): Radar ENEM

Item 8 do checklist. Base: `docker-compose.yml`, `nginx/nginx.conf`, `app/main.py`,
`app/web_app.py` e as medições de [`RELATORIO.md`](./RELATORIO.md). Preços e teto de
orçamento são os da seção 7 do relatório (US$ 13,96/mês; teto de US$ 25/mês).

**Convenção:** a coluna "Base" diz de onde vem cada afirmação. *Medido* aponta uma evidência
em `evidencias/`. *Código* foi deduzido da leitura do código (testes de falha na seção 6).

## 1. Mapa dos pontos críticos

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

Linha tracejada: se o componente cai, a API continua calculando (o código trata Postgres,
Redis e MinIO como *best-effort*). Vermelho: se cai, o usuário fica sem o serviço.

## 2. Inventário e classificação

| # | Componente | Instâncias | O que acontece se cair | Efeito para o usuário | Base | Prob. | Impacto |
|---|---|---|---|---|---|---|---|
| 1 | Host (VM, disco, zona) | 1 | Tudo para, e os volumes dependem do mesmo disco | Indisponibilidade total | Código | Baixa | **Crítico** |
| 2 | `radar-proxy` (Nginx) | 1 | Nada chega à aplicação | Indisponibilidade total | Código | Baixa | **Crítico** |
| 3 | `radar-enem-web` | 1 container (2 workers × 4 threads) | Proxy responde 502/504 | Indisponibilidade total | **Medido**: incidente de 30/11 deu 504 com todos os containers `healthy` (`12_incidente.txt`) | Média | **Crítico** |
| 4 | `radar-enem-calculadora` | 1 container (2 workers) | `/health` do web retorna 503; o cálculo falha | Indisponibilidade da função principal | **Medido**: `/health` 503 e cálculo 503 (`14_spof_testes.txt`) | Média | **Crítico** |
| 5 | PostgreSQL | 1 | A API continua calculando, mas não grava nem lista o histórico | Degradação (histórico) | **Medido**: `/health` 200, cálculo 200 com `postgres: false` (`14_spof_testes.txt`) | Média | Alto para durabilidade, baixo para disponibilidade |
| 6 | Redis | 1 | Todo cálculo passa a ser refeito (sem cache) | Mais lento | **Medido**: `/health` 200, cálculo 200 com `origem: calculo` (`14_spof_testes.txt`) | Média | Baixo |
| 7 | MinIO | 1 | Os arquivos JSON deixam de ser exportados | Nenhum visível | Código | Média | Baixo |
| 8 | Dependências externas (DNS, certificado TLS, provedor) | 1 cada | Domínio ou HTTPS inacessível | Indisponibilidade total | Código | Baixa | Alto |

Há dois fatores agravantes já observados:

- O `web_app` chegou a **50,85% de CPU, o limite de 0,5 CPU**, sob rajada (`10_tabela_metricas.md`).
  Ele é o gargalo e também um SPOF; a mesma ação ajuda nos dois problemas.
- O health check do Docker roda dentro do container e não enxerga a rede. O incidente
  mostrou o container `healthy` com o serviço fora do ar. Detectar essa falha exige
  testar `/health` **pelo proxy**.

## 3. Mitigações avaliadas (custo × benefício)

| Opção | Atua sobre | Custo mensal | Benefício | Decisão |
|---|---|---|---|---|
| **M1.** Monitor externo de `GET /health` pelo proxy (3 falhas seguidas, a cada 30 s) | 1 a 4 (detecção) | US$ 0 (plano gratuito de um monitor externo) | Reduz o tempo até perceber a falha; automatiza o alerta do item 6 | **Adotar** |
| **M2.** Duas réplicas do `web_app` atrás do mesmo proxy (`--scale web_app=2`) | 3 (e o gargalo de CPU) | US$ 0 de infraestrutura. Memória: cerca de +70 MiB reais (medido em repouso) e +192 MiB no limite do compose | Uma réplica cai e a outra atende; dobra a folga de CPU do gargalo medido | **Adotar** |
| **M3.** Reinício automático e *health checks* (`restart: unless-stopped`) | 2 a 7 | US$ 0, já implementado | Recupera falhas de processo sem intervenção | **Já existe** |
| **M4.** Recuperação a frio: snapshot do EBS + `.env` guardado fora da VM + `docker compose up` em instância nova | 1 (e 5) | US$ 1,00 (snapshot, já no orçamento do relatório) | Permite reconstruir o serviço se o host se perder; protege os dados | **Adotar** (ver RTO) |
| **M5.** Segunda instância em outra zona + Application Load Balancer | 1 e 2 | ALB a partir de ~US$ 16,43 + 2ª `t3.micro` (7,59) + disco (1,60) = **≈ US$ 25,62 a mais**, total ≈ US$ 39,58 | Eliminaria o SPOF do host | **Descartar**: ultrapassa o teto de US$ 25 em ~58%, e o banco precisaria de replicação |
| **M6.** Banco gerenciado com Multi-AZ | 5 | Não cotado | Alta disponibilidade e backup do banco | **Descartar**: serviço adicional, sem justificativa para este volume. Cotar na calculadora da AWS antes de reconsiderar |

## 4. Decisão e risco residual

Adotar **M1, M2, M3 e M4**: custo adicional de cerca de US$ 1,00/mês, dentro do teto, e cobre
as falhas mais prováveis (processo, container e rede interna).

**Risco aceito:** o host único (SPOF 1) e o proxy (SPOF 2) permanecem. A alta disponibilidade
completa (M5) custaria cerca de 58% acima do teto, para um serviço de baixo volume e sem
contrato de nível de serviço. Em troca, o plano é recuperar a frio:

| Falha | Recuperação | Tempo |
|---|---|---|
| Container (processo, rede interna) | Seção "O que fazer quando cair" do `RUNBOOK.md` | **11 s medido** (incidente de 30/11) |
| Host perdido | Nova instância, restaurar o snapshot e `docker compose up -d` | Estimativa de 20 a 30 min |

## 5. Ambiente de publicação (ajustar quando for definido)

O plano acima foi escrito para a instância única prevista no relatório (AWS `t3.micro`). Se o
deploy final for num serviço gratuito de hospedagem, o SPOF de host passa a ser o próprio
serviço: uma instância só, que pode ser reiniciada a qualquer momento e "dormir" por
inatividade, com banco de dados de validade limitada. Nesse caso, atualizar as linhas 1, 5 e 8
da tabela e o tempo de recuperação.

## 6. Resultados dos testes de falha (06/12/2026)

`scripts/fase3_spof.py` parou um componente por vez e chamou `GET /health` e
`POST /exibir_nota` pelo proxy (`evidencias/14_spof_testes.txt`):

| Componente parado | `/health` | Cálculo | Confere com o esperado? |
|---|---|---|---|
| Redis | 200 | 200, `origem: calculo` (sem cache) | Sim |
| PostgreSQL | 200 | 200, `persistencia.postgres: false` | Sim |
| `calculadora_api` | 503 (`dependencia_calculadora: indisponivel`) | 503 | Sim |
| `web_app` | 502 | 502 | Sim |

Tempo até o `/health` voltar a 200 depois de religar: `calculadora_api` 4,0 s e `web_app` 2,0 s.
Para Redis e PostgreSQL o valor foi 0,0 s porque o `/health` **nunca saiu de 200**; não é o
tempo de recuperação deles.

![Teste de falha por componente e tabela de resumo](prints/14_spof_testes.png)

*Teste de falha por componente e tabela de resumo*

### O que os testes revelaram

- **O `/health` não enxerga a perda do PostgreSQL nem do Redis.** Com o banco parado ele
  respondeu 200 e `status: ok`; só a resposta do `POST` mostrou `postgres: false`. Logo, um
  monitor externo de `/health` (M1) detecta indisponibilidade total, **mas não a perda do
  histórico**. Para cobrir isso, o `/health` do web teria de repassar o estado de
  armazenamento que a calculadora já calcula (`armazenamento` em `/health` da API), ou o
  monitor teria de checar também a resposta do `POST`.
- **Divergência entre banco e arquivos.** Com o PostgreSQL parado, o MinIO continuou
  recebendo as exportações (`object_storage: true`, `postgres: false`). Durante uma queda do
  banco, existem arquivos exportados sem a linha correspondente em `app.resultados`.
- **Depois de religar o PostgreSQL, reiniciar a `calculadora_api`** para retomar a gravação do
  histórico (ver `RUNBOOK.md`).
