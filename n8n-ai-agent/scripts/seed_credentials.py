"""Crea en n8n las credenciales de la práctica (OpenAI, Valkey y pgvector) y del triaje (token del webhook y Anthropic) con la CLI, leyendo `.env`.

Las llaves nunca se escriben en un archivo del repositorio ni se imprimen: el JSON viaja por stdin al contenedor.
Los IDs son fijos para que los workflows importados encuentren sus credenciales.

    python3 scripts/seed_credentials.py        (con el stack en marcha; o: task credentials)
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("  #")[0].strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def build(env: dict[str, str]) -> list[dict]:
    return [
        {"id": "cred-ai-openai", "name": "S12 OpenAI", "type": "openAiApi",
         "data": {"apiKey": env.get("OPENAI_API_KEY") or "sin-llave-configurada", "url": env.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"}},
        {"id": "cred-ai-valkey", "name": "S12 Valkey", "type": "redis",
         "data": {"host": "valkey", "port": 6379, "database": 0, "password": env.get("VALKEY_PASSWORD") or "valkey-solo-laboratorio"}},
        {"id": "cred-ai-pgvector", "name": "S12 pgvector", "type": "postgres",
         "data": {"host": "pgvector", "port": 5432, "database": "vectordb", "user": "pgvector",
                  "password": env.get("PGVECTOR_PASSWORD") or "pgvector-solo-laboratorio", "ssl": "disable"}},
        {"id": "cred-s12-webhook", "name": "S12 Token webhook", "type": "httpHeaderAuth",
         "data": {"name": "X-API-Key", "value": env.get("N8N_WEBHOOK_TOKEN") or "token-tickets-solo-laboratorio"}},
        {"id": "cred-s12-anthropic", "name": "S12 Anthropic", "type": "anthropicApi",
         "data": {"apiKey": env.get("ANTHROPIC_API_KEY") or "sin-llave-configurada"}},
    ]


def main() -> int:
    env = {**read_env(ROOT / ".env"), **{k: v for k, v in os.environ.items() if k in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "N8N_WEBHOOK_TOKEN", "ANTHROPIC_API_KEY")}}
    if not env.get("OPENAI_API_KEY"):
        print("Aviso: OPENAI_API_KEY está vacío en .env; los workflows con modelo no podrán llamarlo.", file=sys.stderr)
    command = ["docker", "compose", "exec", "-T", "n8n", "sh", "-c",
               "cat > /tmp/creds.json && n8n import:credentials --input=/tmp/creds.json; rc=$?; rm -f /tmp/creds.json; exit $rc"]
    result = subprocess.run(command, input=json.dumps(build(env)), text=True, cwd=ROOT, capture_output=True)
    print(result.stdout.strip().splitlines()[-1] if result.stdout.strip() else "")
    if result.returncode != 0:
        print(result.stderr[-500:], file=sys.stderr)
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
