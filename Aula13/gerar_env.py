"""Cria Aula13/.env com senhas aleatorias. Uso: python gerar_env.py"""
import secrets
import sys
from pathlib import Path

destino = Path(__file__).resolve().parent / ".env"
if destino.exists():
    sys.exit(f"{destino} ja existe. Apague antes se quiser gerar novas senhas "
             "(e remova o volume do banco: docker compose down -v).")

valores = {
    "APP_VERSION": "v4",
    "AMBIENTE": "producao",
    "BIND_ADDR": "127.0.0.1",
    "POSTGRES_USER": "radar_admin",
    "POSTGRES_DB": "radar",
    "POSTGRES_PASSWORD": secrets.token_hex(24),
    "RADAR_BACKEND_PASSWORD": secrets.token_hex(24),
    "REDIS_PASSWORD": secrets.token_hex(24),
    "MINIO_ROOT_USER": "radar-" + secrets.token_hex(4),
    "MINIO_ROOT_PASSWORD": secrets.token_hex(24),
    "HISTORICO_TOKEN": secrets.token_hex(24),
}
destino.write_text("".join(f"{k}={v}\n" for k, v in valores.items()), encoding="utf-8")
print(f"Criado {destino} (nao versionar).")
