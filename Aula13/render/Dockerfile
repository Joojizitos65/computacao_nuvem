# Imagem unica para o Render (plano gratuito: um servico, sem rede privada gratuita).
# Reune a calculadora (FastAPI, so em 127.0.0.1:8001) e o web (Flask, porta publica $PORT).
# Contexto de build: a raiz do repositorio.
FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

# libpq e runtime do psycopg2
RUN apt-get update && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY Aula13/app/requirements-api.txt Aula13/app/requirements-web.txt ./
RUN pip install --no-cache-dir -r requirements-api.txt -r requirements-web.txt

COPY Aula13/app/main.py Aula13/app/web_app.py ./
COPY Aula13/render/start.sh ./

# Usuario sem privilegios
RUN useradd --create-home appuser
USER appuser

EXPOSE 10000

CMD ["sh", "start.sh"]
