#!/usr/bin/env bash
# Install local embedding model deps for knowledge base vector search.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
pip3 install -r "${ROOT}/requirements-kb.txt"
echo "OK — restart onboarding-api to load local embedding model"
