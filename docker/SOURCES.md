# Third-party sources fetched during Docker build

These files are intentionally **not** committed. [`docker/fetch-lexical-data.sh`](fetch-lexical-data.sh)
and [`docker/seed-database.sh`](seed-database.sh) download and import them while building the image.

| Source | URL / origin | License / terms |
|---|---|---|
| SUBTLEX-CH combined UTF-8 zip | https://www.ugent.be/pp/experimentele-psychologie/en/research/documents/subtlexch/subtlexch131210.zip | Research use; cite Cai & Brysbaert (2010) |
| OpenHowNet core resources | via `OpenHowNet` Python package (`sprachapp setup hownet`) | MIT; follow OpenHowNet citation guidance |
| HSK 3.0 grammar JSON | https://github.com/krmanik/HSK-3.0 (`New HSK (2025)/HSK Grammar/json/`) | Attribute upstream + official HSK 3.0 syllabus |

Runtime queries use only the seeded SQLite database. Raw dumps are discarded from the final image layer after import.
