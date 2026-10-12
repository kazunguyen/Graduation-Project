#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT_DIR/.env.gcloud"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE" >&2
  exit 1
fi

set -a
source "$ENV_FILE"
set +a

for name in GCP_PROJECT_ID GCP_REGION ARTIFACT_IMAGE_URI; do
  value="${!name:-}"
  if [[ -z "$value" || "$value" == REPLACE_WITH_* ]]; then
    echo "Set $name in .env.gcloud first." >&2
    exit 1
  fi
done

gcloud config set project "$GCP_PROJECT_ID"
gcloud builds submit "$ROOT_DIR" \
  --config "$ROOT_DIR/deployment/cloudbuild.yaml" \
  --substitutions "_IMAGE_URI=$ARTIFACT_IMAGE_URI" \
  --timeout=90m
echo "Pushed: $ARTIFACT_IMAGE_URI"
