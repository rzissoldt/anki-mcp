#!/usr/bin/env sh
# Import downloaded lexical sources into a seed SQLite database.
set -eu

ROOT="${1:-/app}"
cd "${ROOT}"

export SPRACHAPP_DATABASE_URL="${SPRACHAPP_DATABASE_URL:-sqlite:///./data/app.db}"
export HOWNET_DATA_DIR="${HOWNET_DATA_DIR:-./data/hownet}"
export HSK_GRAMMAR_DIR="${HSK_GRAMMAR_DIR:-./data/hsk_grammar}"
export SUBTLEX_PATH="${SUBTLEX_PATH:-./data/subtlex/subtlexch131210.zip}"
export SPRACHAPP_LOG_LEVEL="${SPRACHAPP_LOG_LEVEL:-INFO}"

mkdir -p "$(dirname "${SPRACHAPP_DATABASE_URL#sqlite:///}")" "${HOWNET_DATA_DIR}"

echo "Migrating database..."
sprachapp db upgrade

echo "Downloading OpenHowNet core resources..."
sprachapp setup hownet

echo "Importing OpenHowNet..."
sprachapp hownet import

echo "Importing SUBTLEX-CH..."
sprachapp subtlex import "${SUBTLEX_PATH}"

echo "Importing HSK grammar..."
sprachapp hsk-grammar import "${HSK_GRAMMAR_DIR}"

echo "Seed database ready:"
sprachapp db stats --json
