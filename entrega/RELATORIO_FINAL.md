# Infraestrutura em Nuvem: Projeto Integrador Radar ENEM

**Unidade curricular:** Computação em Nuvem (4ª fase CDIA)

| Identificação | |
|---|---|
| Equipe | João Vitor Lucas Schmidt, Lucas Jahn, Filipe e Bernardo |
| Repositório no GitHub | https://github.com/Joojizitos65/computacao_nuvem (branch `entrega-final`) |
| URL pública | **[PENDENTE: publicação]** |

| Integrante | Camada(s) sob responsabilidade | Commits / evidências no GitHub |
|---|---|---|
| João Vitor Lucas Schmidt | Operação, deploy e infraestrutura | `a32e5c3`, `b84c86b`, `e97ca6f`, `a2d626c` |
| Lucas Jahn | Backend e aplicação | Repositório do app: `0f5d801`, `254cd97`. Infraestrutura: **[preencher]** |
| Filipe | Dados e aplicação | Repositório do app: `bf35f85`, `60844be`. Infraestrutura: **[preencher]** |
| Bernardo | Observabilidade e custos | **[preencher]** |

O repositório do app é https://github.com/Joao-Vitor2/cdia-projetoAplicado3 (branch `jahn`),
copiado para `radar-enem/` (ver `radar-enem/ORIGEM.md`).

## Situação dos 18 itens

| Itens | Assunto | Situação |
|---|---|---|
| 1 a 7 | Segurança, rede, observabilidade e custos | Executados na stack final |
| 8 | Pontos únicos de falha | Documentado |
| 9 a 12 | Desempenho antes e depois | Executados e medidos |
| 13 | URL pública | **Pendente** |
| 14 | Arquitetura e justificativa | Documentado; provedor a confirmar |
| 15 | Camadas de dados | Documentado com volumes medidos |
| 16 e 17 | RUNBOOK, backup e recuperação | Documentados; restauração e rollback testados |
| 18 | Limpeza de recursos | **Pendente** (depende da publicação) |

**Ambiente das medições:** 30/11/2026, Windows 11, Docker Desktop (Engine 29.10.1), 12 CPUs,
com limites de CPU e memória por container. Evidências em `producao/evidencias/`.

---

# Bloco 1: Segurança, redes e observabilidade

## Item 1. Segregação de rede e portas mínimas

```mermaid
flowchart LR
    U["Usuário"] -->|"HTTP :8080"| P
    subgraph PUB["public-net"]
        P["Proxy Nginx"]
    end
    subgraph APP["app-net (interna, sem saída para a internet)"]
        S["Radar ENEM (Streamlit) :8501"]
    end
    P --> S
    S -->|"somente leitura"| V[("Volume de dados")]
```

| Porta | Serviço | Exposição | Justificativa |
|---|---|---|---|
| 8080 (80/443 na nuvem) | Proxy | Pública | Único ponto de entrada |
| 8501 | Aplicação | Interna | Só o proxy acessa |
| 22 | SSH do servidor | Somente IP de administração (planejado) | Gerência |
| Banco e cache | Não existem nesta arquitetura | Nenhuma | O app lê arquivos colunares |

O banco e o cache do laboratório das aulas anteriores foram retirados porque o app real não
os usa: manter serviços ociosos aumentaria custo e superfície de ataque.

```text
radar-prod_public-net | Internal=false | radar-prod-proxy
radar-prod_app-net    | Internal=true  | radar-prod-proxy radar-prod-app
Teste a partir do host:  8501 BLOQUEADO (OK)   8080 ABERTO (esperado)
```

## Item 2. Isolamento de dados

`05_isolamento_dados.txt`:

| Verificação | Resultado |
|---|---|
| Montagem do volume | `radar-prod-dados -> /app/dados`, gravável = `false` |
| Escrita em `/app/dados` e em `/app` | `Read-only file system` |
| Usuário do processo | `uid=1000(appuser)`, sem root |
| Saída para a internet a partir do app | Falha (`Could not resolve host`) |
| Microdados brutos no servidor | Ausentes: só `analytics`, INSE e dicionário |
| Acesso a arquivos pelo proxy | `/main.py`, `/.env` e `.parquet` respondem 404 |

## Item 3. Zero credenciais no repositório

| Controle | Resultado |
|---|---|
| `gitleaks detect --log-opts=--all` | 7 commits, `no leaks found` (`01_gitleaks_historico.txt`) |
| Pre-commit com chave fictícia | Commit bloqueado (`02_precommit_bloqueio.txt`) |
| `.env` ignorado e não versionado | `git check-ignore -v` confirma (`03_env_protegido.txt`) |
| Segredos na imagem Docker | Nenhum (`06_imagem_docker.txt`) |
| Segredos exigidos pela stack | Nenhum |

**Ressalva declarada.** A inspeção manual do histórico encontrou senhas padrão de laboratório
nos commits `40f7472` (Aula 08) e `6a9d32c` (Aula 11). Elas foram retiradas dos arquivos
atuais, mas **permanecem no histórico**; o `gitleaks` não as aponta. A equipe decidiu não
reescrever o histórico. Os valores serviam apenas ao laboratório local e não são usados pela
stack final.

## Item 4. IAM, matriz de permissões e plano de correção

Política proposta para a nuvem: sem conta root no uso diário, MFA nas contas humanas e
identidade própria para a aplicação.

| Identidade | Responsável | Permissão atribuída | Negado | Justificativa |
|---|---|---|---|---|
| Admin / Ops | João Vitor | Provedor, deploy e configuração | Alterar dados brutos | Quem publica não precisa mexer nos dados |
| Dev Backend | Lucas Jahn | Push em branch e leitura de logs | Acesso ao servidor e ao billing | Código e diagnóstico bastam |
| Eng. de Dados | Filipe | Leitura e escrita nas camadas `raw`, `processed` e `analytics` | Firewall, IAM e billing | Trabalha só nos dados |
| SRE / FinOps | Bernardo | Leitura de métricas, logs e custos; alertas | Deploy e escrita em dados | Observar não exige alterar |
| Aplicação (`appuser`) | Serviço | Ler `analytics`, INSE e dicionário | Escrever em disco, root, capacidades do Linux, saída de rede | O app só consulta |

Regra de Deny explícito para a camada de dados na nuvem (não aplicada, pois a conta ainda
não foi criada):

```json
{ "Version": "2012-10-17", "Statement": [{
  "Sid": "DevNaoApagaDados", "Effect": "Deny",
  "Action": ["s3:DeleteObject*", "s3:DeleteBucket", "s3:PutLifecycleConfiguration", "ec2:DeleteVolume"],
  "Resource": ["arn:aws:s3:::radar-enem-processed", "arn:aws:s3:::radar-enem-processed/*",
    "arn:aws:ec2:*:*:volume/*"],
  "Condition": { "StringEquals": { "aws:PrincipalTag/papel": "dev" } }
}]}
```

**Auditoria anti-BOLA:** o app não tem rotas de administração, exportação ou busca por
identificador, e não grava dados de usuários. O endpoint `/_stcore/metrics` estava público e
foi bloqueado no proxy (404, `07_rotas.txt`).

### Plano de correção

| ID | Achado | Ação | Situação |
|---|---|---|---|
| P1 | Senhas de laboratório no histórico Git | Não reutilizar os valores | Aceito pela equipe, com o risco declarado no item 3 |
| P2 | Métricas internas do Streamlit públicas | Bloqueio no Nginx | Corrigido e verificado |
| P3 | Memória no limite com 4 análises simultâneas (1324 MiB) | Limite de 2 cálculos simultâneos | Corrigido: 1047 MiB |
| P4 | Ranking de municípios empatados mudava entre execuções | Camada `analytics` fixa o resultado | Mitigado; avisar os autores do app |
| P5 | Extrator baixa um certificado intermediário por HTTP | Usar HTTPS ou conferir o hash | Pendente (só afeta a máquina de preparo) |
| P6 | Tráfego sem HTTPS | Terminar TLS na entrada pública | Pendente (publicação) |
| P7 | Alertas não automatizados | Verificação externa do `/health` | Pendente |

## Item 5. Logs, métricas, tempo de resposta e falha

### Rajada HTTP: 200 requisições, 10 threads (`20_carga_http.txt`)

| Métrica | Repouso | Durante a rajada |
|---|---|---|
| CPU proxy / app | 0,00% / 0,35% | cerca de 26% / 72% |
| Memória proxy | 14,6 MiB de 64 | 16,8 MiB |
| Memória app | 51,6 MiB de 1280 | 52,9 MiB |
| Latência média / p95 / máxima | n/a | 15,8 / 59,5 / 154,6 ms |
| HTTP 2xx / 4xx / 5xx | n/a | 120 / 80 / 0 (os 404 são provocados) |

A rajada HTTP não dispara o cálculo, que no Streamlit usa WebSocket; por isso o cálculo foi
medido à parte, em um container com os mesmos limites do app.

### Carga no cálculo: 60 análises, 4 em paralelo (`21_carga_analises.txt`)

| Métrica | Sem limite | Com limite de 2 |
|---|---|---|
| Latência média | 1110 ms | 993 ms |
| p95 | 1937 ms | 1483 ms |
| Análises por segundo | 3,8 | 4,1 |
| Pico de memória do processo | 1324 MiB | **1047 MiB** |
| Sucesso / recusadas | 56 / 4 | 56 / 4 (entradas inválidas provocadas) |

### Logs reais de sucesso e de erro

```text
INFO analise ok uf='Paraíba' area='Redação' duracao_ms=988
WARNING analise recusada uf='Mato Grosso' area='Redação': Município 'Municipio Inexistente' não encontrado.
"GET /health HTTP/1.1" 200 2
"GET /.env HTTP/1.1" 404 146
upstream timed out (110: Operation timed out) while connecting to upstream ... "GET /health HTTP/1.1" 504
```

### Incidente simulado (`12_incidente.txt`)

| Campo | Registro |
|---|---|
| Quem injetou / quem atendeu | Falha sorteada pelo script; plantão feito pelo assistente de IA Claude Code, sem conhecer o sorteio |
| Detecção (20:37:19) | `/health` com **HTTP 504** |
| Investigação | `running`, `OOM=false`, container **sem nenhuma rede** |
| Evidência | Log do proxy: `upstream timed out` para o app |
| Causa raiz | App desconectado da `app-net` |
| Recuperação | `docker network connect --alias app radar-prod_app-net radar-prod-app` |
| Validação | HTTP 200 e teste de interface completo |
| MTTR | **9 s** (baixo porque o plantão foi automatizado) |

## Item 6. Alerta operacional

| Campo | Alerta 1: indisponibilidade | Alerta 2: memória |
|---|---|---|
| Métrica | Status do `/health` pelo proxy | Memória do `radar-prod-app` |
| Limiar e janela | Diferente de 200 em 3 verificações, a cada 30 s | Acima de 85% de 1280 MiB por 5 min |
| Impacto | Serviço fora (no incidente, erro 504) | Risco de encerramento por falta de memória |
| Ação | Coletar evidências e seguir a seção 11 do RUNBOOK | Reduzir o paralelismo ou aumentar a instância |

## Item 7. Custos e controle de ociosidade

Estimativa para uma instância em `us-east-1`, 730 h/mês, preços sob demanda consultados em
30/11/2026, em dólar, sem impostos. Ainda não há recurso contratado.

| Serviço | Configuração | US$/mês | Risco de cobrança inesperada | Contenção |
|---|---|---|---|---|
| EC2 | t3.small (2 vCPU, 2 GiB) | 15,18 | Instância ociosa ligada; créditos de CPU excedentes | Desligar após a correção; alerta de créditos |
| EBS gp3 | 20 GB | 1,60 | Volume órfão | Excluir junto com a instância |
| IPv4 público | 1 | 3,65 | Cobrado mesmo sem uso | Liberar IPs sem uso |
| Snapshot | até 20 GB | 1,00 (não verificado) | Acúmulo | Reter os 7 últimos |
| S3 Standard | 5 GB (dados e backups) | 0,12 | Versões antigas | Regra de ciclo de vida |
| Tráfego de saída | até 100 GB | 0,00 | Excedente por GB | Alerta de tráfego |
| **Total** | | **21,55** | | |

**Orçamento:** teto de US$ 35/mês, alertas em 70% (US$ 24,50) e 100%. NAT Gateway (cerca de
US$ 32,85) e balanceador (a partir de US$ 16,43) foram evitados.

A proposta de `t3.micro` (1 GiB) feita na Aula 13 valia para o laboratório. O app real chega
a 1047 MiB sob carga e **não cabe** em 1 GiB.

Fontes: [t3.small](https://www.economize.cloud/resources/aws/pricing/ec2/t3.small),
[t3.medium](https://calculator.holori.com/aws/ec2/t3.medium/us-east-1),
[VPC](https://aws.amazon.com/vpc/pricing/), [EBS](https://aws.amazon.com/ebs/pricing),
[S3](https://upstash.com/blog/aws-s3-pricing-explained-2026),
[tráfego](https://www.cloudflare.com/learning/cloud/what-is-aws-data-transfer-pricing/).

---

# Bloco 2: Disponibilidade, desempenho e otimização

## Item 8. Pontos únicos de falha

```mermaid
flowchart LR
    U["Usuário"] --> IP["IP público ❶"] --> VM
    subgraph VM["Servidor único ❷"]
        P["Proxy ❸"] --> S["App ❹"] --> V[("Disco com os dados ❺")]
    end
    INEP["Site do INEP ❻"] -.->|"preparo dos dados"| ETL["Máquina de preparo"]
```

| Ponto | Impacto | Mitigação | Custo adicional | Decisão |
|---|---|---|---|---|
| ❶ IP e DNS | URL inacessível | IP fixo | Já incluído (US$ 3,65) | Adotar |
| ❷ Servidor ou zona | Tudo fora | Segunda instância em outra zona com balanceador | Cerca de US$ 35 a 40 por mês | Não adotar: custo maior que o dobro para um projeto acadêmico. Recriar pelo Git e pelo pacote |
| ❸ Proxy | Tudo fora | Reinício automático e health check | Zero | Adotado |
| ❹ App em um único container | Serviço fora | Reinício automático; réplica exigiria mais memória | Instância maior | Reinício adotado; réplica não |
| ❺ Disco | Perda dos dados | Pacote de backup fora do servidor, com SHA-256 | Centavos | Adotado (restauração testada) |
| ❻ INEP | Não gera dados novos | Guardar o pacote e a camada `processed` | Centavos | Adotado |
| Pessoa única com acesso | Ninguém opera | Segundo administrador e RUNBOOK | Zero | RUNBOOK pronto; segundo acesso pendente |

Limitação: a política de reinício do Docker age quando o processo termina; um container
`unhealthy` ou desconectado da rede não é corrigido sozinho. Por isso o alerta externo.

## Item 9. Consulta representativa

`main.analisar()`, executada a cada clique em **Comparar minha nota**: calcula a posição do
candidato no grupo de mesmo INSE, o percentil no grupo, na UF e no Brasil, o recorte por
perfil, as distribuições para os gráficos e as médias por UF e município, sobre
**2.836.806 candidatos** do Enem 2023.

Método (`producao/bench/medir.py`): processo novo, 2 CPUs, três candidatos diferentes (SC,
SP e BA) e **5 execuções** por cenário.

## Item 10. Linha de base (antes)

| Execução | Carregar base (s) | Análise média (s) | Primeira resposta (s) | Pico de memória (MiB) |
|---|---|---|---|---|
| 1 | 0,828 | 1,242 | 3,016 | 1998 |
| 2 | 0,736 | 1,112 | 2,574 | 2119 |
| 3 | 0,688 | 1,358 | 2,904 | 2121 |
| 4 | 0,715 | 1,183 | 2,671 | 2112 |
| 5 | 0,698 | 1,311 | 2,916 | 2076 |
| **Mediana** | **0,715** | **1,242** | **2,904** | **2112** |

Diagnóstico: cerca de metade de cada análise recalculava tabelas que **não dependem do
candidato**, e o cruzamento com o INSE acontecia no próprio servidor.

## Item 11. Melhoria aplicada: pré-cálculo da camada `analytics`

Arquivo `radar-enem/analytics.py` e ligação em `radar-enem/main.py`:

- uma vez, após a extração, grava a base **já cruzada com o INSE**, só com as colunas usadas e
  tipos compactos, em Parquet;
- grava prontas as médias por nível, por área, por UF e por município;
- o app lê esses arquivos; `RADAR_ANALYTICS=0` restaura o comportamento original.

```python
if analytics.ativo(ano_atual()):
    agregados = analytics.ler_agregados(ano_atual())
    media_por_nivel = agregados['media_por_nivel']
```

Os cálculos são as mesmas funções do app. Em **150 candidatos sorteados não houve nenhuma
diferença** de resultado (`11_equivalencia.json`). Entre municípios empatados na média, a
posição no ranking pode trocar: no código original ela já variava entre duas execuções (97
dos 150 casos).

## Item 12. Antes x depois

| Métrica (mediana de 5) | Antes | Depois | Variação |
|---|---|---|---|
| Análise média | 1,242 s | **0,314 s** | -75% |
| Carregar a base | 0,715 s | 0,156 s | -78% |
| Primeira resposta | 2,904 s | 1,133 s | -61% |
| Memória após a carga | 1385 MiB | 312 MiB | -77% |
| Pico de memória | 2112 MiB | **683 MiB** | -68% |
| Dados necessários no servidor | 318 MB | 36 MB | -89% |

Execuções depois (análise média): 0,314; 0,328; 0,292; 0,296; 0,324 s (`12_depois.jsonl`).

### Desempenho x custo

| Cenário | Memória exigida | Instância | Total estimado |
|---|---|---|---|
| Antes: pico de 2112 MiB com um usuário | 4 GiB | t3.medium (US$ 30,37) | US$ 36,74/mês |
| Depois: pico de 1047 MiB sob carga | 2 GiB | t3.small (US$ 15,18) | **US$ 21,55/mês** |

Economia estimada de US$ 15,19 por mês (41%). Custo da melhoria: cerca de 4 s para gerar a
camada e 36 MB de armazenamento. Contrapartida: ao atualizar os dados é preciso gerar a
camada de novo.

**Revisão arquitetural:** uma única instância de 2 GiB atende ao uso esperado. Com mais
acessos simultâneos, o próximo passo é aumentar a CPU (os cálculos enfileiram) antes de
pensar em várias instâncias.

---

# Bloco 3: Base arquitetural, persistência e produção

## Item 13. URL pública e processo de deploy

**[PENDENTE]** URL, captura do navegador e confirmação do serviço de hospedagem.

Processo preparado: clonar o repositório, copiar o pacote de dados, restaurar e subir o
Compose (RUNBOOK, seção 5). Variáveis de ambiente na seção 3 do RUNBOOK; nenhuma é segredo.

## Item 14. Arquitetura final e justificativa

```mermaid
flowchart LR
    U["Usuário"] -->|"80/443"| FW["Firewall do provedor"]
    subgraph NUVEM["Servidor virtual (planejado)"]
        FW --> P["Proxy Nginx"]
        P -->|"app-net interna"| S["Streamlit"]
        S -->|"leitura"| V[("analytics")]
        M["Logs, health check e docker stats"] -.- P
        M -.- S
    end
    subgraph PREP["Máquina de preparo"]
        INEP["INEP"] --> R["raw"] --> PR["processed"] --> AN["analytics"]
    end
    AN -->|"pacote .tar.gz + SHA-256"| V
```

**Modelo escolhido: servidor virtual (IaaS) com Docker Compose.**

| Opção | Avaliação |
|---|---|
| **VM com Compose** | Escolhida: controle de rede, proxy, logs e limites; mesmo ambiente do teste; custo previsível |
| Streamlit Community Cloud | Descartada: sem controle da rede, do proxy e dos logs do servidor |
| PaaS gratuita (ex.: Render) | Descartada: suspende o serviço sem uso e redes privadas são pagas |
| Serverless | Descartada: o Streamlit mantém conexão aberta e centenas de MB em memória |
| Kubernetes | Descartada: complexidade sem necessidade para um servidor |

**Provedor:** **[A CONFIRMAR]**. A estimativa de custo usa a AWS (EC2 em `us-east-1`).

| Risco técnico | Efeito | Tratamento |
|---|---|---|
| Servidor único | Indisponibilidade | RUNBOOK e backup (item 8) |
| Memória de 2 GiB | Encerramento sob pico | Limite de paralelismo e alerta |
| Sem HTTPS ainda | Tráfego legível | TLS na publicação |
| Créditos de CPU da família T | Lentidão sob carga contínua | Monitorar créditos |
| Imagens de terceiros | Deixar de existir (ocorreu com o MinIO no laboratório) | Versões fixadas |

## Item 15. Camadas de dados, volumetria e retenção

```mermaid
flowchart LR
    I["INEP"] --> R["raw<br/>zip + CSV"] --> P["processed<br/>Parquet"] --> A["analytics<br/>Parquet pré-calculado"] --> APP["app<br/>memória da sessão"]
```

| Camada | Conteúdo e volume medido | Armazenamento | Retenção | Acesso |
|---|---|---|---|---|
| `raw` | Zip de 524 MB e CSV de 1,7 GB | Volume `radar-dados` na máquina de preparo | Pode ser apagada após validar a `processed`; o INEP republica | Só o preparo |
| `processed` | Parquet de 318 MB e INSE de 4,3 MB | Mesmo volume | Até a próxima edição | Preparo escreve |
| `analytics` | 36 MB (base de 35 MB e agregados) | Volume `radar-prod-dados` no servidor | Manter os 3 últimos pacotes | App somente leitura |
| `app` | Nada é gravado; logs com rotação de 30 MB por container | Memória e logs do Docker | Sessão; logs rotativos | Operação lê |

**Custo de persistência (estimado):** cerca de 2,6 GB em `raw`, `processed` e pacotes no S3
Standard, perto de US$ 0,06 por mês, já coberto pelos US$ 0,12 do item 7.

## Item 16. Documentação operacional

[`RUNBOOK.md`](https://github.com/Joojizitos65/computacao_nuvem/blob/entrega-final/RUNBOOK.md):
descrição, pré-requisitos, variáveis, inicialização, health check, logs, monitoramento,
portas, atualização e rollback. Rollback testado: imagem anterior saudável em 8 s e retorno em
7 s (`41_rollback.txt`).

## Item 17. Backup e recuperação

| O quê | Como |
|---|---|
| Código | Git |
| Dados do app | `python producao/dados.py empacotar`: 39,9 MB com SHA-256, guardado fora do servidor |
| Restauração | `python producao/dados.py carregar`, conferindo o SHA-256 |
| Queda | Diagnóstico e correção na seção 11 do RUNBOOK |

Teste (`40_backup_restauracao.txt`): restauração em volume separado em **3 s**, com 2.836.806
linhas e os mesmos percentis da produção.

## Item 18. Limpeza de recursos ociosos

**[PENDENTE]** Ainda não há recursos na nuvem. Após a publicação, anexar a captura do painel
com os recursos ativos.

No ambiente local (`50_recursos.txt`) restam os containers parados e os volumes do
laboratório das Aulas 08 e 13, e o container concluído do preparo de dados. Serão removidos
após a correção, junto com o Docker da máquina de teste.
