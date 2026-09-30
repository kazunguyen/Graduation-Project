#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
set -a
source "$ROOT_DIR/.env.gcloud"
set +a

for name in GCP_PROJECT_ID GCP_REGION GCS_BUCKET_URI ARTIFACT_IMAGE_URI STEP03_OUTPUT_URI; do
  value="${!name:-}"
  if [[ -z "$value" || "$value" == REPLACE_WITH_* ]]; then
    echo "Set $name in .env.gcloud first." >&2
    exit 1
  fi
done

MACHINE_TYPE="${VERTEX_STEP04_MACHINE_TYPE:-n1-standard-4}"
MAX_SKIPPED_VULNERABILITIES="${PREFILTER_MAX_SKIPPED_VULNERABILITIES:-0}"
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
STEP03_INPUT_URI="$GCS_BUCKET_URI/grace-filter/step_03/input/devign"
OUTPUT_URI="$GCS_BUCKET_URI/grace-filter/step_04/runs/$RUN_ID"

gcloud config set project "$GCP_PROJECT_ID"
COMMAND=(
  gcloud ai custom-jobs create
  --project="$GCP_PROJECT_ID"
  --region="$GCP_REGION"
  --display-name="grace-filter-step04-$RUN_ID"
  --worker-pool-spec="replica-count=1,machine-type=$MACHINE_TYPE,container-image-uri=$ARTIFACT_IMAGE_URI"
  --args="step04,--step03-input-uri=$STEP03_INPUT_URI,--step03-output-uri=$STEP03_OUTPUT_URI,--output-uri=$OUTPUT_URI,--max-skipped-vulnerabilities=$MAX_SKIPPED_VULNERABILITIES"
  --format="value(name)"
)
if [[ -n "${VERTEX_SERVICE_ACCOUNT:-}" ]]; then
  COMMAND+=(--service-account="$VERTEX_SERVICE_ACCOUNT")
fi

echo "Step 03 artifacts: $STEP03_OUTPUT_URI"
echo "Output:            $OUTPUT_URI"
JOB_RESOURCE="$("${COMMAND[@]}")"
echo "Submitted Vertex job: $JOB_RESOURCE"
echo "Watch logs: gcloud ai custom-jobs stream-logs \"$JOB_RESOURCE\" --region=\"$GCP_REGION\""
