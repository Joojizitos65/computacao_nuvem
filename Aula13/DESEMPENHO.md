# Experimento de desempenho: Radar ENEM

Itens 9 a 12 do checklist. Dados de `scripts/fase4_desempenho.py`, executado em 04/12/2026
(`evidencias/15_desempenho.txt` e `15_desempenho.md`). Captura de tela do terminal: `prints/15_desempenho.png`.

## 1. Rota crítica escolhida (item 9)

`POST /exibir_nota`: é a função principal do Radar ENEM e a única que atravessa as quatro
camadas (proxy, `web_app`, `calculadora_api` e dados). Em cada pedido sem cache a API:

1. calcula a média das notas (com 50 ms de latência simulada, `LATENCIA_SIMULADA`);
2. grava o resultado no PostgreSQL (`INSERT` em `app.resultados`);
3. exporta um JSON para o MinIO;
4. guarda o valor no Redis (`SETEX`, TTL de 300 s).

Por ser a rota com mais trabalho por requisição, é onde uma otimização muda o consumo de
recursos e o tempo de resposta.

## 2. Melhoria aplicada (item 11)

Duas mudanças, que o experimento mediu em separado e em conjunto:

1. **Cache de resultados no Redis** (`app/main.py`). Chave: `nota:` + SHA-256 (16 primeiros
   caracteres) das notas **ordenadas**, então a mesma lista em outra ordem reaproveita o
   resultado. Em acerto de cache a API responde sem calcular, sem gravar no Postgres e sem
   exportar para o MinIO (`origem: "cache"`). Redis com `allkeys-lru` e `maxmemory` de 48 MB.
2. **Ajuste de instância: limite de CPU do `web_app` de 0,5 para 1,0** (`docker-compose.yml`,
   variável `WEB_CPUS`, novo padrão `1.0`).

**Transparência sobre o método:** o cache já fazia parte da arquitetura da Aula 13. Para obter
a linha de base foi acrescentada a variável `CACHE_ATIVO`, que o desliga **por configuração**.
Os limites de CPU também são parametrizados (`WEB_CPUS`) para que cada cenário seja reproduzível.

## 3. Linha de base: antes (item 10)

Método: 200 requisições por rodada, 10 threads, tiradas de 20 conjuntos fixos de 5 notas
(semente 42). Mesma carga nos três cenários; 1 rodada de aquecimento descartada e 3 rodadas
medidas por cenário; Redis esvaziado antes de cada rodada. Cenário "antes": sem cache e
`web_app` com 0,5 CPU (configuração original).

| Rodada | Média (ms) | p95 (ms) | Máx. (ms) | Req/s | CPU pico web_app | CPU pico calculadora |
|---|---|---|---|---|---|---|
| 1 | 109,0 | 160,8 | 181,5 | 89,7 | 39,0% | 61,7% |
| 2 | 115,9 | 180,0 | 336,0 | 83,5 | 31,8% | 48,3% |
| 3 | 123,7 | 185,9 | 230,4 | 78,7 | 32,7% | 47,7% |
| **Mediana** | **115,9** | **180,0** | **230,4** | **83,5** | **32,7%** | **48,3%** |

Zero erros nas três rodadas. A média varia de 109 a 124 ms entre rodadas idênticas (cerca de
±7%): **diferenças menores que isso não são significativas**.

![Execução do experimento nos três cenários e tabela comparativa](prints/15_desempenho.png)

*Execução do experimento nos três cenários e tabela comparativa*

## 4. Comparativo antes × depois (item 12)

Medianas das 3 rodadas medidas de cada cenário (variação em relação ao "antes"):

| Métrica | ANTES (sem cache, web 0,5 CPU) | CACHE (web 0,5 CPU) | CACHE + CPU (web 1,0 CPU) |
|---|---|---|---|
| Latência média | 115,9 ms | 109,1 ms (−6%) | **62,9 ms (−46%)** |
| Latência p95 | 180,0 ms | 189,1 ms (+5%) | **126,7 ms (−30%)** |
| Latência máxima | 230,4 ms | 207,5 ms (−10%) | 226,3 ms (−2%) |
| Vazão | 83,5 req/s | 89,2 req/s (+7%) | **154,1 req/s (+85%)** |
| CPU pico `web_app` | 32,7% | 51,2% | 51,0% |
| CPU pico calculadora | 48,3% | 27,8% (−43%) | 28,6% (−41%) |
| Respostas vindas do cache | 0% | 90% | 90% |
| Erros (não 200) | 0 | 0 | 0 |

### O que os números mostram

- **O cache sozinho não melhorou a latência.** A queda de 6% na média e a alta de 5% no p95
  estão dentro do ruído (±7%). Uma primeira execução, sem aquecimento, deu o mesmo resultado
  (+2% na média). O cache funcionou: 90% das respostas vieram dele e o CPU da calculadora caiu
  cerca de 43%. Esse ganho ficou na API e não chegou ao usuário.
- **O gargalo era o `web_app` limitado a 0,5 CPU.** Com o cache, o CPU do `web_app` subiu de
  33% para 51%, no teto do limite (a rajada da seção 5 do relatório já tinha mostrado 50,85%).
  Dobrar o limite elevou a vazão em 85% e reduziu a latência média em 46% e o p95 em 30%.
- **A hipótese de que o gerador de carga limitasse o teste perdeu força:** no último cenário
  ele chegou a 217 req/s numa das rodadas, bem acima dos ~90 req/s dos outros cenários.

### Limitações (declarar na entrega)

- **Falta o controle "sem cache + web 1,0 CPU".** Sem ele não dá para separar quanto do ganho
  vem do cache e quanto vem do CPU. O que os dados sustentam é a melhoria **combinada**; o
  cache isolado não trouxe ganho de latência neste teste.
- **Poucas rodadas e variação alta:** são 3 por cenário. No cenário final a rodada 3 foi
  atípica (45,6 ms, 217 req/s, CPU de 17,6%/10,2%) e a rodada 2 teve p95 de 203 ms; a
  mediana reduz o efeito, mas não o elimina.
- **Amostragem de CPU grosseira:** o pico vem de `docker stats --no-stream` a cada poucos
  segundos. O CPU de pico do `web_app` ficou em ~51% nos dois últimos cenários mesmo com
  vazões diferentes, então esses valores servem como indício, não como prova. A conclusão
  sobre o gargalo se apoia na mudança de latência e vazão ao dobrar o limite.
- **A carga favorece o cache:** 20 conjuntos de notas reutilizados (90% de acertos). Com notas
  todas distintas o ganho do cache tende a zero. No Radar ENEM real, a taxa de acertos
  dependeria de quantos estudantes consultam as mesmas notas, o que não foi medido.

### Análise de impacto: desempenho × custo

- **Custo de infraestrutura: nenhum serviço novo.** O cache usa a memória que o Redis já
  reserva (limite de 96 MiB no compose) e o limite de CPU é só uma configuração. A estimativa
  mensal do relatório permanece em US$ 13,96.
- **Custo de risco:** os limites de CPU do compose somam agora 3,5 CPUs, acima dos 2 vCPUs
  planejados para a `t3.micro`. São tetos, não reservas, então só pesam se todos os serviços
  forem exigidos ao mesmo tempo. Como alertado na seção 7 do relatório, carga contínua numa
  instância T3 consome créditos de CPU. **Validar na própria instância** e voltar `WEB_CPUS`
  para `0.5` se os créditos se esgotarem.
- **Efeito colateral do cache:** só o primeiro pedido de cada conjunto de notas é gravado no
  Postgres e exportado ao MinIO, então o histórico deixa de registrar as repetições. Decisão
  consciente: o histórico passa a registrar cálculos distintos.
- **Relação ganho × custo:** quase 2× de vazão e −46% de latência média sem custo mensal
  adicional é um ótimo retorno. O principal preço é o risco de créditos de CPU, acima.

### Revisão arquitetural final (EaD 6)

O experimento mostrou que otimizar a camada de dados não adianta se a camada web é o limite:
o gargalo se deslocou da calculadora para o `web_app`. Próximos passos, em ordem:

1. Se for preciso mais capacidade, a opção mais barata é o que o `SPOF.md` já propõe
   (M2: duas réplicas do `web_app`), que dobra a capacidade e elimina esse ponto único.
2. Escalar verticalmente a instância só depois, porque custa dinheiro e a opção anterior
   não custa.

## 5. Como reproduzir

```bash
docker compose -f Aula13/docker-compose.yml up -d --build
python3 Aula13/scripts/fase4_desempenho.py
```

O script mede 3 cenários, recria `calculadora_api` e `web_app` com a configuração de cada um
e, no fim, deixa a stack nos padrões do compose (cache ligado, `web_app` com 1,0 CPU).
