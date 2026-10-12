#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
set -a
source "$ROOT_DIR/.env.gcloud"
set +a

for name in GCP_PROJECT_ID GCP_REGION GCS_BUCKET_URI ARTIFACT_IMAGE_URI; do
  value="${!name:-}"
  if [[ -z "$value" || "$value" == REPLACE_WITH_* ]]; then
    echo "Set $name in .env.gcloud first." >&2
    exit 1
  fi
done

MACHINE_TYPE="${VERTEX_MACHINE_TYPE:-n1-standard-4}"
ACCELERATOR_TYPE="${VERTEX_ACCELERATOR_TYPE:-NVIDIA_TESLA_T4}"
ACCELERATOR_COUNT="${VERTEX_ACCELERATOR_COUNT:-1}"
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
INPUT_URI="$GCS_BUCKET_URI/grace-filter/step_03/input/devign"
OUTPUT_URI="$GCS_BUCKET_URI/grace-filter/step_03/runs/$RUN_ID"

gcloud config set project "$GCP_PROJECT_ID"

COMMAND=(
  gcloud ai custom-jobs create
  --project="$GCP_PROJECT_ID"
  --region="$GCP_REGION"
  --display-name="grace-filter-step03-$RUN_ID"
  --worker-pool-spec="replica-count=1,machine-type=$MACHINE_TYPE,accelerator-type=$ACCELERATOR_TYPE,accelerator-count=$ACCELERATOR_COUNT,container-image-uri=$ARTIFACT_IMAGE_URI"
  --args="step03,--input-uri=$INPUT_URI,--output-uri=$OUTPUT_URI,--batch-size=32"
  --format="value(name)"
)
if [[ -n "${VERTEX_SERVICE_ACCOUNT:-}" ]]; then
  COMMAND+=(--service-account="$VERTEX_SERVICE_ACCOUNT")
fi

echo "Input:  $INPUT_URI"
echo "Output: $OUTPUT_URI"
JOB_RESOURCE="$("${COMMAND[@]}")"
echo "Submitted Vertex job: $JOB_RESOURCE"
echo "Watch logs: gcloud ai custom-jobs stream-logs \"$JOB_RESOURCE\" --region=\"$GCP_REGION\""
