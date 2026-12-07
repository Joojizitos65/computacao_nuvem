# Camadas de dados, volumetria e retenção: Radar ENEM

Item 15 do checklist. Documenta as quatro camadas (`raw`, `processed`, `analytics` e `app`).
**Duas estão implementadas e duas são planejadas**; a tabela diz qual é qual. Os volumes são
**estimativas por premissa**, não medições, e estão marcados como tal. Os custos usam os preços
da seção 7 do [`RELATORIO.md`](./RELATORIO.md).

## 1. Visão geral

```mermaid
flowchart LR
    I[("Microdados do ENEM<br/>(fonte externa)")] -.->|"ingestão (fora do escopo)"| RAW
    subgraph PLAN["Planejado, não implementado"]
        RAW["raw<br/>arquivos originais, imutáveis"]
        PROC["processed<br/>dados limpos, formato colunar"]
    end
    RAW -.-> PROC
    PROC -.->|"carga"| AN
    subgraph IMPL["Implementado (PostgreSQL)"]
        AN["analytics<br/>estatisticas_area"]
        APP["app<br/>resultados"]
    end
    API["calculadora_api"] -->|"SELECT"| AN
    API -->|"INSERT"| APP
    API -->|"cache"| R[("Redis")]
    API -->|"exporta JSON"| M[("MinIO<br/>bucket radar-exports")]
```

Linha tracejada: ainda não existe no projeto. O escopo da avaliação exclui o pipeline de ETL e
a análise estatística, então `raw` e `processed` são especificadas, mas não populadas.

## 2. As camadas

| Camada | Estado | Conteúdo | Serviço de armazenamento | Acesso |
|---|---|---|---|---|
| `raw` | **Planejada** | Arquivos originais dos microdados, sem alteração | Bucket de objetos (S3 ou compatível), com versionamento | Eng. de Dados: leitura e escrita. Aplicação: sem acesso |
| `processed` | **Planejada** | Dados limpos e tipados em formato colunar (Parquet), regeneráveis a partir do `raw` | Bucket de objetos | Eng. de Dados: leitura e escrita. Aplicação: sem acesso |
| `analytics` | **Implementada** | Estatísticas consolidadas por área (`analytics.estatisticas_area`: área, média, desvio) | PostgreSQL, schema `analytics` | Aplicação (`radar_backend`): somente `SELECT` |
| `app` | **Implementada** | Histórico de cálculos feitos pelos usuários (`app.resultados`) | PostgreSQL, schema `app` | Aplicação: `SELECT` e `INSERT`. Sem `UPDATE`, `DELETE` ou DDL |

Camadas auxiliares, todas implementadas:

| Componente | Conteúdo | Serviço | Durabilidade |
|---|---|---|---|
| Cache | Resultados já calculados (chave = hash das notas ordenadas) | Redis, limite de 48 MB, `allkeys-lru`, TTL de 300 s | Efêmero: se perde, recompõe sozinho |
| Exportações | Um JSON por cálculo novo (`resultados/<id>.json`) | MinIO, bucket `radar-exports` | Duplica o que está em `app.resultados` |

As permissões correspondem à matriz da seção 4 do relatório e, no banco, ao
`db/01-init.sh` (testadas em `evidencias/06_iam_banco.txt`).

## 3. Volumetria estimada

| Camada | Premissa | Estimativa |
|---|---|---|
| `raw` | Alguns GB por edição do ENEM; orçamento do relatório assume 5 GB no S3 | Até ~5 GB |
| `processed` | Formato colunar compactado, bem menor que o bruto | Menos de 1 GB |
| `analytics` | Uma linha por área do conhecimento | Poucos KB |
| `app` | ~300 bytes por linha (5 notas em JSONB, índice, metadados) × 100 mil cálculos distintos | ~30 MB (**premissa**) |
| Exportações (MinIO) | ~300 bytes por JSON × 100 mil | ~30 MB mais overhead do sistema de arquivos |
| Cache (Redis) | Limite configurado | 48 MB, no máximo |

O que foi **medido**: o backup de `app.resultados` com 1620 linhas (geradas pelo experimento de
desempenho) ficou em 53.309 bytes, comprimido (`evidencias/16_backup_restore.txt`). Em repouso, o Postgres usa ~36 MiB de memória e os 6 containers somam
~327 MiB (`evidencias/13_stats_todos_repouso.txt`).

## 4. Retenção

Políticas **propostas** (nenhuma está automatizada no projeto atual):

| Camada | Retenção | Justificativa |
|---|---|---|
| `raw` | Indefinida, com versionamento | É a fonte; sem ela não se reproduz nada |
| `processed` | Pode ser apagada e regerada a partir do `raw` | Derivada; custo de guardar é baixo, mas não é insubstituível |
| `analytics` | Substituída a cada nova carga; manter a versão anterior | Dado consolidado, pequeno |
| `app` | 12 meses; depois arquivar ou anonimizar | É dado de uso; guardar para sempre não traz valor e aumenta o risco |
| Exportações | Igual ao `app` | Mesma origem |
| Cache | 300 s (TTL) | Só acelera |
| Logs dos containers | 3 arquivos de 10 MB por container (`json-file`, configurado no compose) | Rotação já implementada |
| Backups do banco | 7 últimos (ver `RUNBOOK.md`) | Equilíbrio entre proteção e custo |

## 5. Custo de persistência

Preços do relatório: S3 Standard ≈ US$ 0,024/GB·mês (US$ 0,12 por 5 GB) e EBS gp3 = US$ 0,08/GB·mês
(US$ 1,60 por 20 GB).

| Camada | Onde fica | Custo adicional |
|---|---|---|
| `raw` + `processed` | S3 | Até US$ 0,12/mês para 5 GB (já incluído nos US$ 13,96) |
| `analytics`, `app`, cache e exportações | Volumes Docker no disco EBS de 20 GB da instância | US$ 0 adicional: o disco já está no orçamento (US$ 1,60) |
| Backups | Disco e S3 | Snapshot estimado em US$ 1,00/mês (**estimativa não verificada** no relatório) |

Risco principal: crescimento sem retenção automatizada. Como os dados da aplicação são pequenos
(dezenas de MB), o disco de 20 GB só se esgota por logs, backups acumulados ou imagens Docker
antigas, não pelos dados.

## 6. Ambiente de publicação (ajustar quando for definido)

O texto acima vale para o ambiente local e para a instância única prevista no relatório. Num
serviço gratuito de hospedagem, o banco e o cache gratuitos têm limites próprios (por exemplo,
banco com validade limitada e sem backup, cache sem persistência) e o MinIO provavelmente não
existirá. Nesse caso, atualizar as linhas de `app`, cache e exportações e registrar o que foi
removido.
