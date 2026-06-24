#!/usr/bin/env bash
# 资讯 v3 internal API — Hermes onboarding-intel-sync 专用
set -euo pipefail

usage() {
  echo "Usage: intel-api.sh METHOD PATH [JSON_BODY]" >&2
  echo "  METHOD: GET|POST" >&2
  echo "  PATH:   /api/internal/intel/context | …" >&2
  exit 2
}

METHOD="${1:-}"
PATH_PART="${2:-}"
BODY="${3:-}"

[[ -n "$METHOD" && -n "$PATH_PART" ]] || usage
case "$METHOD" in
  GET|POST) ;;
  *) usage ;;
esac
case "$PATH_PART" in
  /api/internal/intel/*) ;;
  *) echo "PATH must start with /api/internal/intel/" >&2; exit 2 ;;
esac

BASE="${ONBOARDING_API_URL:-https://your-domain.example.com}"
BASE="${BASE%/}"
TOKEN="${INTEL_API_TOKEN:-${ONBOARDING_INTERNAL_TOKEN:-}}"

if [[ -z "$TOKEN" ]]; then
  echo "INTEL_API_TOKEN (or ONBOARDING_INTERNAL_TOKEN) not set" >&2
  exit 2
fi

args=(-sS -X "$METHOD" "${BASE}${PATH_PART}" -H "Content-Type: application/json" -H "X-Onboarding-Intel-Token: ${TOKEN}")
if [[ -n "$BODY" && "$METHOD" != "GET" ]]; then
  args+=(-d "$BODY")
fi

exec curl "${args[@]}"
