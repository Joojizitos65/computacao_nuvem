# Deploy do Radar ENEM no Render

Itens 13 e 14 do checklist: serviço de hospedagem, variáveis de ambiente, processo de deploy e
justificativa da escolha. O ambiente local (`docker-compose.yml`) continua sendo a arquitetura
de referência com seis containers; este documento descreve a versão publicada.

**URL pública:** https://radar-enem-onfz.onrender.com (health check: `/health`)

## 1. Por que o Render

| Opção | Modelo | Decisão |
|---|---|---|
| VM em nuvem (AWS, Oracle, etc.) | IaaS | Descartada: exige cadastro com cartão |
| **Render (serviço web + Postgres + Key Value)** | **PaaS** | **Escolhida**: plano gratuito, sem Docker Compose, TLS e URL pública automáticos, deploy direto do GitHub |
| Funções serverless (Vercel, Cloudflare) | Serverless | Descartada: exigiria reescrever a aplicação, que mantém estado em Postgres e Redis |
| GitHub Pages | Hospedagem estática | Descartada: não executa Flask, FastAPI nem banco |

Riscos do plano gratuito: o serviço dorme após 15 minutos sem acesso (a primeira requisição
demora cerca de 1 minuto), o disco é efêmero, o Postgres gratuito expira em 30 dias e a
instância tem 512 MB de memória e CPU compartilhada.

## 2. Arquitetura publicada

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

Diferenças em relação ao ambiente local:

| Local (compose) | Render |
|---|---|
| 6 containers, 4 redes internas | 1 container de aplicação + banco e cache gerenciados |
| Nginx como entrada única | Borda do Render (TLS e proxy) |
| API em container próprio, sem porta no host | API em `127.0.0.1:8001` dentro do mesmo container, sem acesso externo |
| MinIO para exportações | Não existe: sem `S3_ENDPOINT` a API pula essa etapa |
| Conta `radar_backend` só com `SELECT` e `INSERT` | Usuário único do banco gerenciado |
| Senhas no `.env` local | Variáveis de ambiente no painel do Render |

## 3. Variáveis de ambiente

Configuradas no painel do Render (nada disso vai para o repositório).

| Variável | Valor | Sensível? |
|---|---|---|
| `DATABASE_URL` | URL **interna** do Render Postgres (copiar do painel do banco) | **Sim** |
| `REDIS_URL` | URL **interna** do Render Key Value | **Sim** |
| `HISTORICO_TOKEN` | Token aleatório (gerar com o comando abaixo) | **Sim** |
| `INIT_DB` | `true` (cria schemas e tabelas na primeira subida) | Não |
| `AMBIENTE` | `producao` (desliga a documentação da API) | Não |
| `APP_VERSION` | `v4` | Não |

```bash
python3 -c "import secrets; print(secrets.token_hex(24))"
```

## 4. Passo a passo

Pré-requisito: o código (incluindo a pasta `Aula13/render/`) precisa estar no GitHub, em um
repositório que o Render consiga ler (público, ou conectado à sua conta).

1. Crie a conta em [render.com](https://render.com) usando o login do GitHub.
2. **Banco:** *New* → *PostgreSQL* → nome `radar-enem-db`, plano **Free**. Anote a *Internal
   Database URL*.
3. **Cache:** *New* → *Key Value* → nome `radar-enem-cache`, plano **Free**, mesma região do
   banco. Anote a *Internal URL*.
4. **Aplicação:** *New* → *Web Service* → escolha o repositório e a branch, e configure:

   | Campo | Valor |
   |---|---|
   | Language / Runtime | Docker |
   | Dockerfile Path | `Aula13/render/Dockerfile` |
   | Docker Build Context Directory | `.` (raiz do repositório) |
   | Region | a mesma do banco e do cache |
   | Instance Type | **Free** |
   | Health Check Path | `/health` |

5. Em *Environment*, cadastre as variáveis da seção 3 e clique em *Create Web Service*.
6. Espere o build terminar (alguns minutos). O log deve mostrar `[storage] PostgreSQL
   conectado.` e `[storage] Redis conectado.`.

## 5. Verificação

Troque `<url>` pela URL do serviço:

```bash
curl -i https://<url>/health
```

```bash
curl -s -X POST https://<url>/exibir_nota -H 'Content-Type: application/json' -d '{"notas":[720.5,680.0,810.2]}'
```

```bash
curl -s -H "X-Admin-Token: <HISTORICO_TOKEN>" https://<url>/historico
```

Esperado: `/health` com 200, o cálculo com `"postgres":true` e o histórico listando o registro.
Se o serviço estiver dormindo, a primeira chamada demora cerca de 1 minuto.

**Teste externo (exigido pelo checklist):** abra a URL e o `/health` no navegador do celular,
com dados móveis (fora da sua rede local).

Na resposta do cálculo, `"object_storage":false` é esperado: o MinIO não existe no Render.

![Painel do Render com banco, cache e aplicação ativos (plano gratuito, Oregon)](prints/18_render_painel.png)

*Painel do Render com banco, cache e aplicação ativos (plano gratuito, Oregon)*

![Health check da aplicação publicada, no navegador](prints/18_render_health_navegador.jpg)

*Health check da aplicação publicada, no navegador*

![Teste externo: health check aberto no celular com dados móveis (5G)](prints/18_render_celular.jpg)

*Teste externo: health check aberto no celular com dados móveis (5G), fora da rede local*

![Aplicação publicada respondendo na raiz](prints/18_render_raiz_navegador.jpg)

*Aplicação publicada respondendo na raiz*

![curl no health check e no cálculo, com persistência no Postgres](prints/18_render_curl.png)

*`curl` no health check (HTTP 200) e no cálculo, com `postgres: true`*

![Logs do serviço: conexão com PostgreSQL e Redis e requisições atendidas](prints/18_render_logs.png)

*Logs do serviço: conexão com PostgreSQL e Redis e requisições atendidas*

## 6. Atualização e rollback

- **Atualizar:** um `git push` na branch conectada dispara um novo deploy automático.
- **Rollback:** no painel do serviço, aba *Events*/*Deploys*, escolha um deploy anterior e
  use *Rollback*.
- **Logs:** aba *Logs* do serviço. **Métricas:** aba *Metrics* (CPU, memória, tráfego).
- **Backup do banco:** o Postgres gratuito não tem backup automático. Use um `pg_dump` pela URL
  externa do banco e guarde o arquivo fora do Render.

## 7. Teste local da imagem (antes de subir)

Na raiz do repositório:

```bash
docker build -f Aula13/render/Dockerfile -t radar-render .
```

```bash
docker run --rm -p 10000:10000 -e AMBIENTE=producao radar-render
```

Em outro terminal, `curl -i http://127.0.0.1:10000/health` deve responder 200. Sem banco nem
cache configurados, a API calcula normalmente e apenas não persiste.
