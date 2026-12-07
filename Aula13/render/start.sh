#!/bin/sh
# Um container, dois processos:
#   - calculadora (FastAPI) em 127.0.0.1:8001, sem acesso externo
#   - web (Flask + gunicorn) na porta publica $PORT, que o Render define (padrao 10000)
# O web ja fala com a calculadora em localhost:8001 por padrao.
python -m uvicorn main:app --host 127.0.0.1 --port 8001 --workers 1 &

exec gunicorn --bind "0.0.0.0:${PORT:-10000}" --workers 1 --threads 4 \
     --worker-tmp-dir /dev/shm --access-logfile - web_app:app
