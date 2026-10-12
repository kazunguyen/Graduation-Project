#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
set -a
source "$ROOT_DIR/.env.gcloud"
set +a

for name in GCP_PROJECT_ID GCS_BUCKET_URI; do
  value="${!name:-}"
  if [[ -z "$value" || "$value" == REPLACE_WITH_* ]]; then
    echo "Set $name in .env.gcloud first." >&2
    exit 1
  fi
done

gcloud config set project "$GCP_PROJECT_ID"
gcloud storage rsync "$ROOT_DIR/step_03_prefilter_features/input/devign" \
  "$GCS_BUCKET_URI/grace-filter/step_03/input/devign" --recursive
