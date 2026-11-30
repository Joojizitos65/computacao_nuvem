#!/bin/sh
# Executado pelo postgres apenas na primeira inicializacao do volume.
# Cria as camadas de dados e a conta de servico radar_backend (menor privilegio).
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v senha="$RADAR_BACKEND_PASSWORD" <<'SQL'
CREATE ROLE radar_backend LOGIN PASSWORD :'senha';

CREATE SCHEMA analytics;
CREATE SCHEMA app;

-- Camada analytics: dados consolidados, somente leitura para a aplicacao
CREATE TABLE analytics.estatisticas_area (
    area    TEXT PRIMARY KEY,
    media   NUMERIC(6,2) NOT NULL,
    desvio  NUMERIC(6,2) NOT NULL
);

-- Camada app: historico de calculos gerado pela aplicacao
CREATE TABLE app.resultados (
    id          UUID PRIMARY KEY,
    notas       JSONB NOT NULL,
    nota_corte  NUMERIC(6,2) NOT NULL,
    versao      TEXT NOT NULL,
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT now()
);

REVOKE ALL ON SCHEMA public FROM PUBLIC;

GRANT USAGE ON SCHEMA analytics, app TO radar_backend;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO radar_backend;
ALTER DEFAULT PRIVILEGES IN SCHEMA analytics GRANT SELECT ON TABLES TO radar_backend;
-- INSERT apenas no historico. Sem UPDATE, DELETE, TRUNCATE ou DDL.
GRANT SELECT, INSERT ON app.resultados TO radar_backend;
SQL
