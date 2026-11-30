# Preparacao dos dados: roda o extrator do grupo (radar-enem/extrator_microdados.py).
# O codigo e montado em /app e os dados ficam no volume montado em /dados.
FROM python:3.11-slim

# 7z e exigido pelo extrator para descompactar o zip do INEP
RUN apt-get update && apt-get install -y --no-install-recommends p7zip-full \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir "polars>=1.0.0,<2.0.0" "fastexcel>=0.10.0" "requests>=2.31.0" "certifi>=2024.0.0"

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /dados
CMD ["python", "/app/extrator_microdados.py", "2023"]
