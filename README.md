# Computação em Nuvem: Projeto Integrador Radar ENEM

Infraestrutura do Radar ENEM, aplicação que compara a nota de um candidato com os microdados
do Enem.

## Entrega final (branch `entrega-final`)

| Caminho | Conteúdo |
|---|---|
| [`entrega/RELATORIO_FINAL.md`](entrega/RELATORIO_FINAL.md) | Relatório com os 18 itens |
| [`RUNBOOK.md`](RUNBOOK.md) | Operação, backup e recuperação |
| [`radar-enem/`](radar-enem/) | Aplicação (ver [origem e autores](radar-enem/ORIGEM.md)) |
| [`producao/`](producao/) | Compose, proxy, pipeline de dados, testes e evidências |

Subir localmente:

```bash
python producao/dados.py preparar && python producao/dados.py empacotar
python producao/dados.py carregar
docker compose -f producao/docker-compose.yml up -d --build --wait
# http://127.0.0.1:8080
```

## Histórico das aulas

`Aula07/`, `Aula08/`, `Aula11/`, `Aula12/` e `Aula13/`.
