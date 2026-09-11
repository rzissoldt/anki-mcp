#!/usr/bin/env sh
# Seed persistent volume DB from the image on first start.
set -eu

DATA_DIR="${SPRACHAPP_DATA_DIR:-/app/data}"
DB_PATH="${DATA_DIR}/app.db"
SEED_DB="${SPRACHAPP_SEED_DB:-/opt/sprachapp/seed/app.db}"

mkdir -p "${DATA_DIR}"

if [ ! -f "${DB_PATH}" ]; then
  if [ ! -f "${SEED_DB}" ]; then
    echo "entrypoint: missing seed database at ${SEED_DB}" >&2
    exit 1
  fi
  echo "entrypoint: seeding ${DB_PATH} from image"
  cp "${SEED_DB}" "${DB_PATH}"
fi

exec "$@"
