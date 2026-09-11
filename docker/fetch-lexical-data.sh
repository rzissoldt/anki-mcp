#!/usr/bin/env sh
# Download third-party lexical sources. Intended for Docker image builds.
set -eu

ROOT="${1:-/app}"
SUBTLEX_DIR="${ROOT}/data/subtlex"
HSK_DIR="${ROOT}/data/hsk_grammar"
TMP_DIR="${ROOT}/data/.download-tmp"

SUBTLEX_URL="${SUBTLEX_URL:-https://www.ugent.be/pp/experimentele-psychologie/en/research/documents/subtlexch/subtlexch131210.zip}"
HSK_BASE_URL="${HSK_BASE_URL:-https://raw.githubusercontent.com/krmanik/HSK-3.0/main/New%20HSK%20(2025)/HSK%20Grammar/json}"
CURL_UA="${CURL_UA:-Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36}"

curl_get() {
  curl -fsSL --retry 3 --retry-delay 2 \
    -A "${CURL_UA}" \
    -H 'Accept: */*' \
    -H 'Referer: https://www.ugent.be/pp/experimentele-psychologie/en/research/documents/subtlexch' \
    "$@"
}

mkdir -p "${SUBTLEX_DIR}" "${HSK_DIR}" "${TMP_DIR}"

echo "Downloading SUBTLEX-CH combined UTF-8 zip..."
curl_get "${SUBTLEX_URL}" -o "${SUBTLEX_DIR}/subtlexch131210.zip"

echo "Downloading HSK 3.0 grammar JSON..."
for name in \
  "HSK 1.json" \
  "HSK 2.json" \
  "HSK 3.json" \
  "HSK 4.json" \
  "HSK 5.json" \
  "HSK 6.json" \
  "HSK 7-9.json"
do
  encoded=$(printf '%s' "${name}" | sed 's/ /%20/g')
  curl_get "${HSK_BASE_URL}/${encoded}" -o "${HSK_DIR}/${name}"
done

cat > "${HSK_DIR}/SOURCE.md" <<'EOF'
# HSK Grammar source

Fetched at image build time from:

- Repository: https://github.com/krmanik/HSK-3.0
- Path: `New HSK (2025)/HSK Grammar/json/`

Only grammar rules are imported. Example sentences are not stored.
EOF

rm -rf "${TMP_DIR}"
echo "Lexical downloads complete."
