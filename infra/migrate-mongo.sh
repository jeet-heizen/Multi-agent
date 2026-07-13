#!/usr/bin/env bash
#
# Migrate the current (Atlas) MongoDB into the self-hosted MongoDB that ships in
# infra/docker-compose.yml. Run this ON THE VM after `docker compose up -d mongo`
# has the self-hosted DB healthy.
#
#   ./infra/migrate-mongo.sh                          # source = DATABASE_URL from apps/api/.env
#   ./infra/migrate-mongo.sh "mongodb+srv://user:pass@cluster/multiagent"   # explicit source
#
# It does a mongodump of the source and a mongorestore (--drop) into the target.
# Idempotent: safe to re-run (it replaces the target collections each time).
#
# Prerequisites:
#   - Docker (the script builds a small mongodb-database-tools image).
#   - The self-hosted `mongo` service is up & healthy (docker compose ps).
#   - infra/.env exists with MONGO_ROOT_USERNAME / MONGO_ROOT_PASSWORD.
#   - This machine's public IP is allow-listed in Atlas → Network Access.
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# ── Load infra/.env for target credentials ──────────────────────────────────
if [[ -f "${SCRIPT_DIR}/.env" ]]; then
  # shellcheck disable=SC1091
  set -a; source "${SCRIPT_DIR}/.env"; set +a
fi

MONGO_ROOT_USERNAME="${MONGO_ROOT_USERNAME:-root}"
if [[ -z "${MONGO_ROOT_PASSWORD:-}" ]]; then
  echo "ERROR: MONGO_ROOT_PASSWORD is not set. Put it in infra/.env (see infra/.env.example)." >&2
  exit 1
fi

# ── Resolve the SOURCE connection string ────────────────────────────────────
SOURCE_URI="${1:-${SOURCE_DATABASE_URL:-}}"
if [[ -z "${SOURCE_URI}" ]]; then
  # Fall back to DATABASE_URL from the API env file (the current Atlas value).
  API_ENV="${REPO_ROOT}/apps/api/.env"
  if [[ -f "${API_ENV}" ]]; then
    SOURCE_URI="$(grep -E '^DATABASE_URL=' "${API_ENV}" | head -n1 | cut -d= -f2- | tr -d '"')"
  fi
fi
if [[ -z "${SOURCE_URI}" ]]; then
  echo "ERROR: no source URI. Pass it as arg 1, set SOURCE_DATABASE_URL, or keep DATABASE_URL in apps/api/.env." >&2
  exit 1
fi

# Derive the database name from the source URI path (…/<db>?…), default multiagent.
DB_NAME="$(printf '%s' "${SOURCE_URI}" | sed -E 's#^[^/]+//[^/]+/([^?]+).*#\1#')"
if [[ -z "${DB_NAME}" || "${DB_NAME}" == "${SOURCE_URI}" ]]; then
  DB_NAME="multiagent"
fi

DUMP_DIR="${SCRIPT_DIR}/mongo-dump"
TOOLS_IMAGE="mongo-tools:local"

echo "──────────────────────────────────────────────────────────────"
echo " Source  : $(printf '%s' "${SOURCE_URI}" | sed -E 's#(//[^:]+:)[^@]+@#\1****@#')"
echo " Target  : mongodb://${MONGO_ROOT_USERNAME}:****@localhost:27017/${DB_NAME} (self-hosted)"
echo " Database: ${DB_NAME}"
echo " Dump dir: ${DUMP_DIR}"
echo "──────────────────────────────────────────────────────────────"
echo "This will DROP and replace the '${DB_NAME}' collections in the self-hosted DB."
read -r -p "Proceed? [y/N] " reply
[[ "${reply}" =~ ^[Yy]$ ]] || { echo "Aborted."; exit 1; }

# ── Build the tools image if needed ─────────────────────────────────────────
if ! docker image inspect "${TOOLS_IMAGE}" >/dev/null 2>&1; then
  echo "Building ${TOOLS_IMAGE} (mongodb-database-tools)…"
  docker build -t "${TOOLS_IMAGE}" -f "${SCRIPT_DIR}/Dockerfile.mongo-tools" "${SCRIPT_DIR}"
fi

mkdir -p "${DUMP_DIR}"

# ── Dump the source ─────────────────────────────────────────────────────────
# --network host lets the container reach both Atlas (internet) and the
# self-hosted mongo on the host's 127.0.0.1:27017.
echo "Dumping source…"
docker run --rm --network host \
  -v "${DUMP_DIR}:/dump" \
  "${TOOLS_IMAGE}" \
  mongodump --uri="${SOURCE_URI}" --out=/dump

if [[ ! -d "${DUMP_DIR}/${DB_NAME}" ]]; then
  echo "ERROR: expected dump at ${DUMP_DIR}/${DB_NAME} but it's missing. Check the source URI / db name." >&2
  exit 1
fi

# ── Restore into the self-hosted target ─────────────────────────────────────
# directConnection via a single --host: the replica set advertises 'mongo:27017'
# (a docker-internal name the host can't resolve), so we connect straight to the
# published loopback port instead of doing replica-set discovery.
echo "Restoring into self-hosted MongoDB…"
docker run --rm --network host \
  -v "${DUMP_DIR}:/dump" \
  "${TOOLS_IMAGE}" \
  mongorestore \
    --host=localhost:27017 \
    --username="${MONGO_ROOT_USERNAME}" \
    --password="${MONGO_ROOT_PASSWORD}" \
    --authenticationDatabase=admin \
    --drop \
    --dir="/dump"

echo "──────────────────────────────────────────────────────────────"
echo "✅ Migration complete."
echo "Next: set DATABASE_URL in apps/api/.env to the self-hosted DB, then restart the API:"
echo
echo "  DATABASE_URL=mongodb://${MONGO_ROOT_USERNAME}:<password>@mongo:27017/${DB_NAME}?replicaSet=rs0&authSource=admin"
echo
echo "  docker compose -f infra/docker-compose.yml up -d --force-recreate api"
echo "──────────────────────────────────────────────────────────────"
