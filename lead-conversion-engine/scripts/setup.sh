#!/usr/bin/env bash
# Linux / VPS version of setup.ps1.   Usage:  bash scripts/setup.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DOCKER_DIR="$ROOT/docker"
ENV_FILE="$DOCKER_DIR/.env"
[ -f "$ENV_FILE" ] || { echo "Missing $ENV_FILE. Copy docker/.env.example to docker/.env and fill it in."; exit 1; }
set -a; . "$ENV_FILE"; set +a
for k in POSTGRES_USER POSTGRES_PASSWORD N8N_ENCRYPTION_KEY PUBLIC_DOMAIN ANTHROPIC_API_KEY; do
  v="${!k:-}"
  if [ -z "$v" ] || [[ "$v" == change-me* ]] || [[ "$v" == *paste* ]]; then echo "Fill $k in docker/.env first."; exit 1; fi
done
COMPOSE_FILES=(-f docker-compose.yml)
[ "${LCE_VPS:-0}" = "1" ] && COMPOSE_FILES+=(-f docker-compose.vps.yml)
dc() { (cd "$DOCKER_DIR" && docker compose "${COMPOSE_FILES[@]}" "$@"); }
wait_n8n() {
  printf 'Waiting for n8n'
  for _ in $(seq 1 90); do
    if curl -fs http://localhost:5678/healthz >/dev/null 2>&1; then echo ' ready.'; return 0; fi
    printf '.'; sleep 2
  done
  echo; echo "n8n not ready after 3 minutes. Check: docker compose logs n8n"; exit 1
}

echo "1/6 Starting containers..."; dc up -d; wait_n8n

echo "2/6 Importing credentials..."
mkdir -p "$DOCKER_DIR/tmp"
CREDS="$DOCKER_DIR/tmp/lce-creds.json"
trap 'rm -f "$CREDS"' EXIT
python3 - "$CREDS" <<'PY'
import json, os, sys
creds = [
  {"id": "LCEpostgres00001", "name": "LCE Postgres", "type": "postgres",
   "data": {"host": "postgres", "port": 5432, "database": "lce", "user": os.environ["POSTGRES_USER"],
            "password": os.environ["POSTGRES_PASSWORD"], "ssl": "disable"}},
  {"id": "LCEanthropic0001", "name": "LCE Anthropic", "type": "anthropicApi",
   "data": {"apiKey": os.environ["ANTHROPIC_API_KEY"], "url": "https://api.anthropic.com"}},
]
open(sys.argv[1], "w").write(json.dumps(creds))
PY
dc exec -T n8n n8n import:credentials --input=/lce-tmp/lce-creds.json
rm -f "$CREDS"

echo "3/6 Importing workflows..."; dc exec -T n8n n8n import:workflow --separate --input=/import/workflows

echo "4/6 Publishing workflows..."
for f in "$ROOT"/n8n/workflows/*.json; do
  id=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['id'])" "$f")
  echo "   $(basename "$f")"; dc exec -T n8n n8n publish:workflow --id="$id" >/dev/null
done

echo "5/6 Restarting n8n..."; dc restart n8n; wait_n8n

ADMIN=$(dc exec -T postgres psql -U "$POSTGRES_USER" -d lce -At -c "SELECT value FROM lce.settings WHERE key='admin_key'")
echo "6/6 Done."
echo
echo "n8n editor:  http://localhost:5678  (or https://$PUBLIC_DOMAIN on a VPS)"
echo "Admin key:   $ADMIN"
echo "Webhooks for the GHL snapshot:"
for p in new-lead inbound-reply stalled-nudge opportunity-won intake; do echo "  https://$PUBLIC_DOMAIN/webhook/lce/$p"; done
