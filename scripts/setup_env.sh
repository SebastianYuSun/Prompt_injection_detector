#!/usr/bin/env bash
# Creates a local venv and installs pipeline dependencies.
# Usage: bash scripts/setup_env.sh
set -euo pipefail
cd "$(dirname "$0")/.."

python3 -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt

if ! command -v pdftotext >/dev/null 2>&1; then
  echo "NOTE: 'pdftotext' (poppler) not found on PATH."
  echo "      One of the four cross-check extractors will report an error until you"
  echo "      install it, e.g.: brew install poppler"
fi

echo "OK - venv ready at .venv/"
echo "Run scans with: .venv/bin/python -m src.main /path/to/paper.pdf --conference neurips2026"
